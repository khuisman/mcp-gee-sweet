"""Drive permission tools.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

Permissions (`share_file`, `list_permissions`, `update_permission`, `remove_permission`,
`transfer_ownership`). `transfer_ownership` requires OAuth — service accounts have no
personal Drive identity to transfer ownership to/from, so Drive's API rejects the
transfer. Its `send_notification` is `Literal[True]` and the request always sends
`sendNotificationEmail=True`: Drive refuses a transfer with the notification disabled
(#1055, #1181). It returns `{"error"}` for the two refusals whose Drive text misleads
(#1181, checked live): a shared drive item (`ownerOnTeamDriveItemNotSupported`) and a
transfer Drive makes only once the new owner accepts a request
(`consentRequiredForOwnershipTransfer`, seen between two gmail.com accounts), a request
this tool doesn't send. Each message is worded from its reason alone, since the rewrite
applies to every account pair Drive sends it for. Every other error raises, including
the cross-organization 400 ("ownership can only be transferred to another user in the
same organization as the current owner"), whose own text is clear and which has come
back under more than one reason. The live results and the consumer `pendingOwner` flow:
`docs/decisions/decision-transfer-ownership-refusals.md`
(docs/decisions/decision-transfer-ownership-refusals.md).

Expirations (#1059, checked live on My Drive and Shared Drive items, which behave the
same). Drive validates them itself and its refusals go to the caller as they are. An
expiration must never be dropped without the caller hearing of it, since that leaves a
permanent grant where a temporary one was asked for: `share_file` refuses an entry with
any key it doesn't know (`valid_until`), and passes every given value on, "" included,
for Drive to refuse. `permissions().create` for someone who already has access is an
upsert that never lowers: sharing a permanent writer as a reader with an expiration
answers 200 and changes nothing, and an expiring writer keeps their own expiration. So
`share_file` reports the role and expiration from Drive's response, never the request's,
and warns when the expiration isn't the requested instant.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, Literal

from googleapiclient.errors import HttpError
from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ..concurrency import report_progress_safe
from ..http_errors import http_error_has_reason
from ..params import NullableRef
from . import _user_fields

logger = logging.getLogger(__name__)


def _entry_principal(perm: Any, perm_type: str | None) -> str:
    """What `share_file`'s progress message names an entry by: its address or
    domain when it has one, else its type. A malformed entry (not a dict) is named
    by its type, which is then None."""
    if isinstance(perm, dict):
        for key in ("email_address", "domain"):
            value = perm.get(key)
            if value:
                return str(value)
    return str(perm_type)


def _same_instant(requested: str, granted: str) -> bool:
    """Whether two RFC 3339 times name the same second: Drive answers in UTC with
    milliseconds, whatever offset and precision it was sent. Never raises, since the
    share has already landed: a time that doesn't parse counts as different, which
    only adds a warning."""
    try:
        a, b = (datetime.fromisoformat(t.upper()) for t in (requested, granted))
        return abs((a - b).total_seconds()) < 1
    except (ValueError, TypeError, OverflowError):
        return False


def register(tool):
    @tool(annotations=ToolAnnotations(title="List File Permissions", read_only_hint=True))
    async def list_permissions(file_id: str, ctx: ToolContext = INJECTED) -> list[dict[str, Any]]:
        """
        List all permissions on a file or folder in Google Drive.

        Args:
            file_id: The Google Drive file or folder ID.

        Returns:
            List of permissions, each with id, type, role, email_address (for user/group),
            domain (for domain permissions), display_name, expiration_time, and deleted flag.
        """
        drive_service = ctx.request_context.lifespan_context.drive_service

        result = await execute_in_thread(
            drive_service.permissions()
            .list(
                fileId=file_id,
                fields="permissions(id,type,role,emailAddress,displayName,domain,expirationTime,deleted)",
                supportsAllDrives=True,
            )
            .execute,
            drive_service,
        )

        return [
            {
                "id": p["id"],
                "type": p.get("type"),
                "role": p.get("role"),
                **_user_fields(p),
                "domain": p.get("domain"),
                "expiration_time": p.get("expirationTime"),
                "deleted": p.get("deleted", False),
            }
            for p in result.get("permissions", [])
        ]

    @tool(annotations=ToolAnnotations(title="Update Permission", destructive_hint=True))
    async def update_permission(
        file_id: str,
        permission_id: str,
        role: str,
        expiration_time: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Change the role, and optionally the expiration, of an existing permission
        for a file or folder.

        Args:
            file_id: The Google Drive file or folder ID.
            permission_id: The permission ID to update (from list_permissions).
            role: New role. One of: 'reader', 'commenter', 'writer'. Pass the current
                  role to change only the expiration.
            expiration_time: When the permission expires and access ends, RFC 3339
                  with an offset, e.g. '2026-06-01T09:00:00Z'. Must be in the future,
                  at most one year ahead. Only a 'user' or 'group' permission can
                  expire, and on a folder only with role 'reader'. If omitted, an
                  expiration the permission already has is kept; to make it
                  permanent, remove the permission and share again.

        Returns:
            Updated permissionId, role and expiration_time (null if it doesn't expire).
        """
        drive_service = ctx.request_context.lifespan_context.drive_service

        _VALID_ROLES = ("reader", "commenter", "writer")
        if role not in _VALID_ROLES:
            return {"error": f"Invalid role '{role}'. Must be one of: {', '.join(_VALID_ROLES)}"}

        body = {"role": role}
        if expiration_time is not None:
            body["expirationTime"] = expiration_time

        result = await execute_in_thread(
            drive_service.permissions()
            .update(
                fileId=file_id,
                permissionId=permission_id,
                body=body,
                supportsAllDrives=True,
                fields="id,role,expirationTime",
            )
            .execute,
            drive_service,
        )

        logger.debug("Updated permission %s on %s → %s", permission_id, file_id, role)
        return {
            "permissionId": result.get("id"),
            "role": result.get("role"),
            "expiration_time": result.get("expirationTime"),
        }

    @tool(annotations=ToolAnnotations(title="Remove Permission", destructive_hint=True))
    async def remove_permission(
        file_id: str, permission_id: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Revoke a permission on a file or folder.

        Args:
            file_id: The Google Drive file or folder ID.
            permission_id: The permission ID to remove (from list_permissions).

        Returns:
            Confirmation with fileId, permissionId, and action taken.
        """
        drive_service = ctx.request_context.lifespan_context.drive_service

        await execute_in_thread(
            drive_service.permissions()
            .delete(
                fileId=file_id,
                permissionId=permission_id,
                supportsAllDrives=True,
            )
            .execute,
            drive_service,
        )

        logger.debug("Removed permission %s from %s", permission_id, file_id)
        return {"fileId": file_id, "permissionId": permission_id, "action": "removed"}

    @tool(
        annotations=ToolAnnotations(title="Transfer File Ownership", destructive_hint=True),
        sa_limitation="no_personal_drive_identity",
    )
    async def transfer_ownership(
        file_id: str,
        new_owner_email: str,
        send_notification: Literal[True] = True,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Transfer ownership of a file or folder to another user.

        Args:
            file_id: The Google Drive file or folder ID.
            new_owner_email: Email address of the new owner.
            send_notification: Always True, so it can be omitted: Drive refuses an
                                ownership transfer whose notification email is
                                disabled, so the new owner is always emailed.

        Returns:
            Confirmation with fileId, new_owner, and permissionId.
            {"error": ...}, with nothing changed, when the file is in a shared
            drive: the shared drive's organization owns its items, so they have
            no owner to transfer. A shared drive organizer can move the item into
            their own My Drive, which makes them its owner.
            {"error": ...}, with nothing changed, when Drive transfers ownership
            only once the new owner accepts a transfer request (as between two
            personal gmail.com accounts), which this tool doesn't send.
            A transfer to an account in another organization raises Drive's own
            error: Drive allows a transfer only within the current owner's
            organization.

        Note:
            Requires a user identity (OAuth, or ADC with user credentials): a
            service identity has no personal Drive to transfer ownership to or
            from, so Drive rejects the transfer.
            Check server://auth-status for your current auth method.
        """
        drive_service = ctx.request_context.lifespan_context.drive_service

        if send_notification is not True:
            # The schema allows only True, so only a caller that skips validation
            # gets here. Drive answers a transfer with a disabled notification with
            # a 403 ("must not be disabled for ownership transfers") before it even
            # looks the file up (confirmed with a nonexistent file ID in the v0.9.2
            # QA pass, #1055), so the value is refused here instead.
            return {
                "error": "send_notification=False is not supported for ownership "
                "transfers: Drive refuses an ownership transfer whose notification "
                "email is disabled, so the new owner is always emailed. Omit the "
                "parameter or pass True."
            }

        try:
            result = await execute_in_thread(
                drive_service.permissions()
                .create(
                    fileId=file_id,
                    body={"type": "user", "role": "owner", "emailAddress": new_owner_email},
                    transferOwnership=True,
                    # Literal, not the parameter: Drive refuses False here (#1181).
                    sendNotificationEmail=True,
                    supportsAllDrives=True,
                    fields="id",
                )
                .execute,
                drive_service,
            )
        except HttpError as e:
            # Drive's own text ("Owner role is invalid for shared drive items.")
            # says neither why nor what to do instead (#1181).
            if http_error_has_reason(e, 403, "ownerOnTeamDriveItemNotSupported"):
                return {
                    "error": f"File {file_id} is in a shared drive, and a shared drive "
                    "item has no owner to transfer: the shared drive's organization "
                    "owns it. Nothing was changed. A shared drive organizer can move "
                    "the item into their own My Drive, which makes them its owner."
                }
            # Drive answers "Consent is required to transfer ownership of a file to
            # another user.", naming neither whose consent nor how to get it (seen
            # between two gmail.com accounts, #1181). The message is worded from the
            # reason alone, so it holds for any pair of accounts Drive sends it for.
            if http_error_has_reason(e, 403, "consentRequiredForOwnershipTransfer"):
                return {
                    "error": f"Drive won't transfer ownership of {file_id} until "
                    f"{new_owner_email} accepts a transfer request, and this tool "
                    "doesn't send one. Nothing was changed. The owner can send the "
                    "request from the file's Share dialog in Drive (Transfer "
                    f"ownership); {new_owner_email} then accepts it."
                }
            raise

        logger.debug("Transferred ownership of %s to %s", file_id, new_owner_email)
        return {
            "fileId": file_id,
            "new_owner": new_owner_email,
            "permissionId": result.get("id"),
        }

    @tool(
        annotations=ToolAnnotations(title="Share File", destructive_hint=True),
        default=True,
        # share_spreadsheet's replacement (#665), so `sheets` keeps a sharing tool.
        groups=("sheets",),
    )
    async def share_file(
        file_id: str,
        permissions: list[dict[str, str]],
        send_notification: bool = True,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Share any file or folder with one or more principals.

        Permission entries share concurrently rather than one at a time. If the
        caller supplied a progressToken, a `notifications/progress` update is sent
        as each share finishes.

        Args:
            file_id: The Google Drive file or folder ID.
            permissions: List of permission entries. Each must have 'type'; 'role'
                         is optional and defaults to 'reader'.
                         Additional fields depend on type:
                           type='user' or 'group' — requires 'email_address'
                           type='domain'          — requires 'domain'
                           type='anyone'          — no extra fields

                         type values: 'user', 'group', 'domain', 'anyone'
                         role values: 'reader', 'commenter', 'writer'

                         Optional 'expiration_time' makes the share temporary: when
                         access ends, RFC 3339 with an offset, in the future and at
                         most one year ahead. Only for type 'user' or 'group', and on
                         a folder only with role 'reader'; Drive refuses the entry
                         otherwise.

                         Example:
                         [
                             {'type': 'user', 'email_address': 'alice@example.com', 'role': 'writer'},
                             {'type': 'domain', 'domain': 'example.com', 'role': 'reader'},
                             {'type': 'anyone', 'role': 'reader'},
                             {'type': 'user', 'email_address': 'bob@example.com',
                              'expiration_time': '2026-06-01T09:00:00Z'},
                         ]
            send_notification: Send notification email to user/group recipients (default True).

        Returns:
            Dictionary with 'successes' and 'failures' lists. A success has the
            role, and the expiration_time if any, that Drive now holds. These can
            differ from the request for someone who already had access: sharing
            never lowers an existing role, and can keep an existing expiration. A
            'warning' says when a requested expiration_time wasn't applied. An entry
            with a field not listed above fails, and grants nothing.
        """
        drive_service = ctx.request_context.lifespan_context.drive_service

        _VALID_TYPES = ("user", "group", "domain", "anyone")
        _VALID_ROLES = ("reader", "commenter", "writer")
        _VALID_KEYS = ("type", "role", "email_address", "domain", "expiration_time")

        total = len(permissions)
        completed = [0]

        async def _share_one(perm: dict[str, str]) -> dict[str, Any]:
            # Whole body runs inside this try/except — a malformed entry (e.g. not a
            # dict) raises from the perm.get() calls below, before any validation-
            # failure return is reached. Catching it here too keeps `entry` echoing
            # the raw input so the failure stays attributable to a specific item.
            perm_type = None
            try:
                perm_type = perm.get("type")
                role = perm.get("role", "reader")
                email_address = perm.get("email_address")
                domain = perm.get("domain")
                # Refused, not ignored: it may be a limit on the access the caller
                # asked for (`valid_until`), and the share would be permanent.
                unknown = [k for k in perm if k not in _VALID_KEYS]

                if perm_type not in _VALID_TYPES:
                    item_result = {
                        "_kind": "failure",
                        "entry": perm,
                        "error": (
                            f"Invalid type '{perm_type}'. Must be one of: {', '.join(_VALID_TYPES)}"
                        ),
                    }
                elif role not in _VALID_ROLES:
                    item_result = {
                        "_kind": "failure",
                        "entry": perm,
                        "error": f"Invalid role '{role}'. Must be one of: {', '.join(_VALID_ROLES)}",
                    }
                elif perm_type in ("user", "group") and not email_address:
                    item_result = {
                        "_kind": "failure",
                        "entry": perm,
                        "error": f"'email_address' required for type='{perm_type}'",
                    }
                elif perm_type == "domain" and not domain:
                    item_result = {
                        "_kind": "failure",
                        "entry": perm,
                        "error": "'domain' required for type='domain'",
                    }
                elif unknown:
                    item_result = {
                        "_kind": "failure",
                        "entry": perm,
                        "error": f"Unknown field(s) {', '.join(map(repr, unknown))}. Valid "
                        f"fields: {', '.join(_VALID_KEYS)}. Use 'expiration_time' to make "
                        "a share temporary.",
                    }
                else:
                    body: dict[str, str] = {"type": perm_type, "role": role}
                    # The elif chain above refused a missing email_address or domain.
                    if perm_type in ("user", "group"):
                        body["emailAddress"] = email_address  # pyright: ignore[reportArgumentType]
                    elif perm_type == "domain":
                        body["domain"] = domain  # pyright: ignore[reportArgumentType]
                    expiration_time = perm.get("expiration_time")
                    if expiration_time is not None:
                        body["expirationTime"] = expiration_time

                    api_result = await execute_in_thread(
                        drive_service.permissions()
                        .create(
                            fileId=file_id,
                            body=body,
                            sendNotificationEmail=send_notification
                            and perm_type in ("user", "group"),
                            supportsAllDrives=True,
                            fields="id,role,expirationTime",
                        )
                        .execute,
                        drive_service,
                    )
                    entry: dict[str, Any] = {
                        "_kind": "success",
                        "type": perm_type,
                        "role": api_result.get("role", role),
                        "permissionId": api_result.get("id"),
                    }
                    granted_expiration = api_result.get("expirationTime")
                    if granted_expiration or expiration_time is not None:
                        entry["expiration_time"] = granted_expiration
                    if expiration_time is not None and not (
                        granted_expiration and _same_instant(expiration_time, granted_expiration)
                    ):
                        actual = (
                            f"expires at {granted_expiration}"
                            if granted_expiration
                            else "does not expire"
                        )
                        entry["warning"] = (
                            f"expiration_time was not applied: this access {actual}. "
                            f"{email_address} already had access, and sharing never "
                            "lowers it. Use update_permission with this permissionId "
                            "to set the role and expiration."
                        )
                    if email_address:
                        entry["email_address"] = email_address
                    if domain:
                        entry["domain"] = domain
                    item_result = entry
            except Exception as e:
                error_details = str(e)
                if hasattr(e, "content"):
                    try:
                        # hasattr above; pyright doesn't narrow an Exception by it.
                        error_content = json.loads(e.content)  # pyright: ignore[reportAttributeAccessIssue]
                        error_details = error_content.get("error", {}).get("message", error_details)
                    except (json.JSONDecodeError, AttributeError, TypeError):
                        # AttributeError/TypeError: e.content parsed as valid JSON
                        # that isn't a dict (e.g. `null` or a JSON array), so .get()
                        # itself raises — this except must not let that escape
                        # _share_one uncaught (QA review, PR #758, finding #3).
                        pass
                item_result = {
                    "_kind": "failure",
                    "entry": perm,
                    "error": f"Failed to share: {error_details}",
                }

            # Reported here, inside the per-item coroutine, so updates stream in as
            # each concurrent share finishes rather than arriving in one burst after
            # asyncio.gather resolves — see #316/#319's original rationale, extended
            # to this tool by #355.
            completed[0] += 1
            # Named by its address or domain where it has one, so entries of one
            # type can be told apart.
            principal = _entry_principal(perm, perm_type)
            await report_progress_safe(
                ctx, completed[0], total, f"{principal}: {item_result['_kind']}", principal
            )
            return item_result

        # return_exceptions=True: _share_one already catches its own errors, but this
        # also lets every in-flight share finish before surfacing an unexpected
        # exception, instead of orphaning in-flight tasks.
        raw = await asyncio.gather(*(_share_one(p) for p in permissions), return_exceptions=True)
        successes = []
        failures = []
        for r in raw:
            if isinstance(r, BaseException):
                failures.append({"entry": None, "error": str(r)})
                continue
            kind = r.pop("_kind")
            (successes if kind == "success" else failures).append(r)

        return {"successes": successes, "failures": failures}

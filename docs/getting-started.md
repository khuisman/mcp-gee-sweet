# Getting started with Claude Desktop

This page takes you from nothing to asking Claude about your own Google Sheets, Docs and Drive files. It's for you if you have Claude Desktop on a Mac and have never set up an MCP server or a Google Cloud project.

You'll do four things:

1. Create a Google Cloud project that lets the server sign in to Google as you.
2. Install `uv` and sign in to Google once from a terminal.
3. Tell Claude Desktop how to start the server.
4. Ask Claude something.

The [README's Quick start](https://github.com/khuisman/mcp-gee-sweet#quick-start) has the same steps in short form. This page adds the detail and what to expect along the way.

## Before you start

You need:

- **A Mac.** These steps are tested on macOS. Windows isn't tested yet. The two differences that are known are noted where they come up.
- **A Google account**, the one whose files you want Claude to work with. A personal Gmail account works, and so does a Google Workspace account from work or school, if your organization lets you create Google Cloud projects.
- **Claude Desktop**, installed and signed in.
- **The Terminal app.** It's in **Applications → Utilities**. You'll paste a few commands into it. You don't need to know any programming.

## 1. Set up Google Cloud

Google only lets an app read your files if the app is registered with Google. Here the app is your own copy of this server, so you register it yourself, in a Google Cloud project only you use. It's free, and you don't need to add a payment method.

Do every step below in the [Google Cloud console](https://console.cloud.google.com/), signed in with the Google account whose files you want to use. **Menu** is the ☰ button at the top left.

### Create a project

Go to **Menu → IAM & Admin → Create a Project**. Enter a name, such as `mcp-gee-sweet`, and click **Create**.

Then check the project picker at the top of the console: it should show the new project. If it shows another one, pick the new one before going on. Everything below happens inside whichever project is selected.

### Turn on the Google APIs

Go to **Menu → APIs & Services → Library**. Search for each API below, open it, and click **Enable**:

- Google Sheets API
- Google Drive API
- Google Drive Activity API
- Google Docs API
- Google Calendar API
- Gmail API

Turn on all six. The server's everyday set of tools covers Sheets, Drive, Docs, Calendar and Gmail, and Claude can find and use the server's other tools when it needs them. One of those, `list_file_activity`, needs the Drive Activity API. If an API is off, the tools that need it return an error that names it.

### Set up the consent screen

The consent screen is the page Google shows when you sign in, asking whether to let the app see your files. Go to **Menu → Google Auth Platform → Branding** and click **Get started**. Then work through the four sections:

- **App Information:** enter an app name (it appears on the consent screen), and pick your own email as the user support email. Click **Next**.
- **Audience:** choose **External**. Click **Next**. (On a Google Workspace account, **Internal** also works if only people in your organization will use it. It skips the test-user step below, and its sign-in doesn't expire after 7 days.)
- **Contact Information:** enter your email. Click **Next**.
- **Finish:** agree to the Google API Services User Data Policy, click **Continue**, then **Create**.

Now add yourself as a test user. An External app starts in testing, and while it's in testing only its test users can sign in to it. Go to **Audience**, click **Add users** under **Test users**, enter your own Google account's address, and click **Save**.

### Create the OAuth client

The OAuth client is a file that identifies your app to Google when you sign in.

1. Go to **Google Auth Platform → Clients** and click **Create Client**.
2. Choose **Application type → Desktop app**, and give it a name.
3. Tick **Use this client for an AI-powered agent**. Every request this server makes comes from Claude, so this describes it accurately, and Google may not let you change it later.
4. Click **Create**.
5. In the dialog that confirms the client was created, click **Download JSON** before you close it. Google shows the full client secret only in that dialog, and a file downloaded later from the **Clients** list doesn't work for signing in. If you closed the dialog without downloading, open the client and add a new secret, or create a new client.

The file lands in your Downloads folder with a name starting `client_secret_`. That's your OAuth client file. Keep it private, like a password.

### About the 7-day sign-in

**With an External app in testing, Google ends your sign-in after 7 days.** That's Google's rule for apps in testing, not a fault in your setup. A week after you sign in, your next request to Claude that uses Google gets an error that carries a Google sign-in link instead of an answer. You'll see the link in Claude's reply. Open it, approve access as you did the first time, and ask Claude again. You don't need to restart Claude Desktop or touch a terminal.

The sign-in link works for 5 minutes. If it has expired by the time you open it, just ask again and you'll get a fresh one.

An **Internal** app (Google Workspace only) doesn't have this limit.

## 2. Install the server and sign in

### Install `uv`

`uv` is a small tool that downloads and runs Python programs. It provides the `uvx` command, which runs this server without you installing anything else. In Terminal:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

If you use Homebrew, `brew install uv` works too, and [uv's installation guide](https://docs.astral.sh/uv/getting-started/installation/) has other ways. When it's done, close Terminal and open a new window, so it picks up the new command. Then check it worked:

```bash
uvx --version
```

It should print a version number.

### Put the OAuth client file in its own folder

This makes a folder called `mcp-gee-sweet` in your home folder and moves the file you downloaded into it, renamed `credentials.json`:

```bash
mkdir -p ~/mcp-gee-sweet
mv ~/Downloads/client_secret_*.json ~/mcp-gee-sweet/credentials.json
```

If Terminal says `no matches found` (or `mv` says `No such file or directory`), there's no `client_secret_` file in Downloads: check where your browser saved it and what it's called. If it says `credentials.json` **is not a directory**, there's more than one `client_secret_` file in Downloads, for example from an earlier try. Move the newest one by its full name instead, such as `mv ~/Downloads/client_secret_1234-abcd.apps.googleusercontent.com.json ~/mcp-gee-sweet/credentials.json`. Pressing Tab after typing `~/Downloads/client_secret_` lists them.

### Sign in to Google once

```bash
CREDENTIALS_PATH=$HOME/mcp-gee-sweet/credentials.json \
TOKEN_PATH=$HOME/mcp-gee-sweet/token.json \
uvx mcp-gee-sweet auth
```

The first run takes a little longer while `uvx` downloads the server. Then your browser opens to Google's sign-in page:

1. Pick the Google account you added as a test user.
2. Google warns that it **hasn't verified this app**. That's expected: the app is yours, and it's in testing. Click **Advanced**, then **Go to** your app's name.
3. Google lists what the app is asking for. If it shows checkboxes, tick all of them: the sign-in fails if one that the tools need is left unticked.
4. Click **Continue**.

The browser then says you can close the window and go back to the terminal, where the command prints the result. It has saved your sign-in as `token.json` in the `mcp-gee-sweet` folder, readable only by your user account. Like `credentials.json`, keep it to yourself.

## 3. Connect Claude Desktop

### Find `uvx`'s full path

Claude Desktop doesn't look for commands where Terminal does, so you'll give it the full path to `uvx`:

```bash
command -v uvx    # e.g. /Users/you/.local/bin/uvx
```

Copy what it prints. (On Windows, `where uvx` gives the path.)

### Add the server to Claude Desktop's config

In Claude Desktop, open **Settings → Developer → Edit Config**. That shows you the config file, `~/Library/Application Support/Claude/claude_desktop_config.json` (on Windows, `%APPDATA%\Claude\claude_desktop_config.json`). Open it in a text editor, such as TextEdit. Add this, putting the path you copied in place of `/Users/you/.local/bin/uvx`, and your own home folder in place of `/Users/you` in the other two paths:

```json
{
  "mcpServers": {
    "mcp-gee-sweet": {
      "command": "/Users/you/.local/bin/uvx",
      "args": ["mcp-gee-sweet"],
      "env": {
        "CREDENTIALS_PATH": "/Users/you/mcp-gee-sweet/credentials.json",
        "TOKEN_PATH": "/Users/you/mcp-gee-sweet/token.json",
        "ENABLED_TOOLS": "default,local-files"
      }
    }
  }
}
```

A few things to check before you save:

- **If the file already has an `mcpServers` block**, add the `"mcp-gee-sweet"` entry inside it rather than adding a second block. Put a comma between it and the entry before it.
- **Write full paths.** The server doesn't understand `~` as your home folder. Your home folder is `/Users/` followed by your Mac user name: `echo $HOME` in Terminal prints it.
- **Keep the quotes and commas exactly as shown.** If the file isn't valid JSON, Claude Desktop ignores it. If TextEdit turned your straight quotes into curly ones, turn off **Edit → Substitutions → Smart Quotes** and retype them.

`ENABLED_TOOLS` chooses which of the server's tools Claude Desktop lists. `default` is the everyday set for Sheets, Docs, Drive, Calendar and Gmail. `local-files` adds the tools that work with files on your Mac: turning a Markdown file into a Google Doc, importing a CSV file into a spreadsheet, and uploading, downloading or syncing folders. [Configuration](configuration.md#tool-filtering) lists every group.

A tool that isn't listed is still within Claude's reach: the server also gives Claude `search_tools`, `run_read_tool` and `run_tool`, which find and run the tools it doesn't list. So leaving out `,local-files` doesn't keep Claude away from the files on your Mac. If you don't want Claude reading or writing files on your Mac, leave out `,local-files` and add `"LOCAL_FILE_ACCESS": "off"` as another line in the `env` block, with a comma after the line before it. [Local file access](configuration.md#local-file-access) has the other settings, such as allowing only one folder.

### Restart Claude Desktop

Quit Claude Desktop completely, with **⌘Q**. Closing the window isn't enough: it keeps running, and only reads the config when it starts. Then open it again.

## 4. Try it

Start a new chat and ask:

> List my most recently modified Google Drive files.

The first time Claude uses one of the server's tools, Claude Desktop asks whether to allow it. Allow it, and Claude replies with your files.

Some more to try. Replace the names with your own files.

**Sheets**

- "Find my spreadsheet called Budget and show me what's on its first sheet."
- "In the Budget spreadsheet, show me the formulas in column D, not just the results."
- "Add a row to the Expenses sheet: today's date, Coffee, 4.50."

**Docs**

- "Read my doc called Project plan and summarize the open questions."
- "Turn `/Users/you/Documents/notes.md` into a Google Doc." (This one uses `local-files`.)
- "In my Project plan doc, make every mention of 'deadline' bold."
- "Make a copy of my Offer letter template doc called Offer for Sam, and replace {{name}} with Sam and {{start_date}} with March 2."

**Drive**

- "Search my Drive for PDFs with 'invoice' in the name from the last 30 days."
- "Create a folder called Receipts 2026."
- "Share the Budget spreadsheet with alex@example.com as a viewer."

Claude can also read and add Calendar events and work with Gmail. **In Claude Desktop, an email Claude sends is saved as a draft, not sent.** The server sends only after you confirm in a form it shows you, and Claude Desktop doesn't show that form. Claude Desktop may ask its own permission question first, showing the recipient, subject and body: allowing it only saves the draft. Open Gmail's **Drafts** folder to review the email and send it yourself. See [Gmail sending](configuration.md#gmail-sending).

## If it doesn't connect

Claude Desktop doesn't show the server's own error messages in its window. When the server stops while starting up, all you see is that it isn't connected, or a note that its connection closed. Work through these in order.

**Check the config file.** Most problems are here. Reopen `claude_desktop_config.json` and check that:

- the `command` path is exactly what `command -v uvx` printed,
- the two paths in `env` point at files that exist, spelled out from `/Users/`, with no `~`, and
- the file is valid JSON: matching braces, straight quotes, a comma between entries but none after the last.

After any change, quit with **⌘Q** and reopen Claude Desktop.

**Read Claude Desktop's log of the server.** Claude Desktop writes everything the server prints to `~/Library/Logs/Claude/mcp-server-mcp-gee-sweet.log`, with no setup. Open it with:

```bash
open ~/Library/Logs/Claude/mcp-server-mcp-gee-sweet.log
```

The error that stopped the server is near the end.

**For more detail, turn on the server's own log.** Add `DEBUG_LEVEL` and `LOG_FILE` as two more lines at the end of the `env` block, so it reads like this, with your own home folder in place of `/Users/you`:

```json
      "env": {
        "CREDENTIALS_PATH": "/Users/you/mcp-gee-sweet/credentials.json",
        "TOKEN_PATH": "/Users/you/mcp-gee-sweet/token.json",
        "ENABLED_TOOLS": "default,local-files",
        "DEBUG_LEVEL": "INFO",
        "LOG_FILE": "/Users/you/mcp-gee-sweet/server.log"
      }
```

Put a comma at the end of the line before the two new ones (here `ENABLED_TOOLS`; if you added `LOCAL_FILE_ACCESS`, that line instead), and none after the last line. Restart Claude Desktop, then open `server.log` in the `mcp-gee-sweet` folder. When you're done, take the two lines out again, and the comma you added before them. [Logging](configuration.md#logging) describes the levels.

**Connected, but Google requests fail?** The server can start without being able to reach Google, for example if `token.json` is missing or Google has ended the sign-in. Then Claude's request returns an error with a sign-in link, as in [About the 7-day sign-in](#about-the-7-day-sign-in): open it, approve, and ask again. To see the server's view of things, attach its `server://auth-status` resource to a chat and ask Claude what it says. It reports how the server signed in to Google, which tools loaded, and anything it can't do.

**Something else?** [Authentication](auth.md#method-b-oauth-20-personal-use-local-dev) covers sign-in in more depth, including what happens when the server needs more Google permissions than your sign-in gave it. You can also [open an issue](https://github.com/khuisman/mcp-gee-sweet/issues) with what you see in `server.log`. Remove your email address and file names first.

## Where to go next

- [Tools](tools.md): everything the server can do, grouped by service.
- [Configuration](configuration.md): choosing tools, caching, logging, and the other settings.
- [Client Setup](client-setup.md): the one-click Claude Desktop bundle, Claude Code, and other clients.
- [Authentication](auth.md): the other ways to sign in, such as a service account for a server that runs unattended.
- [Known Limitations](known-limitations.md): what Google's APIs can't do, and how to work around it.

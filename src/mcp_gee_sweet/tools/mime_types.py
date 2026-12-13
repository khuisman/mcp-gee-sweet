import mimetypes

OCTET_STREAM = "application/octet-stream"

# What a compressed file's guess_type() encoding means as a MIME type. guess_type
# reports "x.csv.gz" as ("text/csv", "gzip"), and the bytes are gzip, not CSV.
_ENCODING_MIME_TYPES = {
    "gzip": "application/gzip",
    "bzip2": "application/x-bzip2",
    "xz": "application/x-xz",
    "compress": "application/x-compress",
    "br": "application/x-brotli",
}

# Python's built-in extension table only. A bare MimeTypes() builds its table from
# the module's built-in defaults; what mimetypes.init() reads from /etc/mime.types,
# Apache's files, or the Windows registry goes only into the module-level database,
# so a guess doesn't depend on the host (PR #928 QA: a Windows host with Excel maps
# .csv to application/vnd.ms-excel).
_MIME_TYPES = mimetypes.MimeTypes()


def guess_mime_type(filename: str) -> str:
    """The file's MIME type from its filename extension, or application/octet-stream
    when unknown.

    A compressed file gets its compression type, not the type of what's inside it
    ("x.csv.gz" is application/gzip, not text/csv; #930). Shared by Gmail
    attachments and Drive uploads (upload_local_file, upload_local_folder,
    sync_folder), so the two can't drift apart.
    """
    mime_type, encoding = _MIME_TYPES.guess_type(filename)
    if encoding:
        return _ENCODING_MIME_TYPES.get(encoding, OCTET_STREAM)
    return mime_type or OCTET_STREAM


# The extensions is_known_extension accepts. Written out, not read from _MIME_TYPES,
# whose table differs between Python versions (.webp and .rst are in some only); it
# holds every supported version's table plus common extensions none of them has.
_KNOWN_EXTENSIONS = frozenset(
    """
    .3g2 .3gp .3gpp .3gpp2 .7z .a .aac .adoc .adts .ai .aif .aifc .aiff .amr .apk .ass .au .avi
    .avif .azw3 .bak .bat .bcpio .bib .bin .blend .bmp .br .bz2 .c .cab .cc .cdf .cfg .chm .cjs
    .class .cmd .conf .cpio .cpp .cr2 .cs .csh .css .csv .db .dcm .deb .diff .djvu .dll .dmg
    .dng .doc .docm .docx .dot .dotm .dotx .dvi .dwg .dxf .efi .emf .eml .env .eot .eps .epub
    .etx .exe .feather .fits .flac .flv .g3 .gdoc .geojson .gif .glb .gltf .go .gsheet .gslides
    .gtar .gz .h .h5 .hdf .heic .heics .heif .hjif .hmpg .hpp .htm .html .ico .ics .ief .img
    .indd .ini .ipynb .iso .ivs .jar .java .jp2 .jpe .jpeg .jpg .jpm .jpx .js .json .jsonl .jsx
    .jxl .key .ksh .kt .latex .less .loas .log .lua .lz .lz4 .lzma .m1v .m3u .m3u8 .m4a .m4b
    .m4v .man .markdown .md .mdx .me .mht .mhtml .mid .midi .mif .mjs .mk3d .mka .mkv .mobi .mov
    .movie .mp2 .mp3 .mp4 .mpa .mpe .mpeg .mpg .mpp .ms .msg .msi .mts .n3 .nc .ndjson .nef .nq
    .nt .numbers .nws .o .obj .oda .odf .odg .odp .ods .odt .ogg .ogv .ogx .opus .otf .p12 .p7c
    .pages .parquet .patch .pbm .pct .pdf .pfx .pgm .php .pic .pict .pkg .pl .png .pnm .pot
    .potm .potx .ppa .ppm .pps .ppsm .ppsx .ppt .pptm .pptx .properties .ps .ps1 .psd .psv .pub
    .pwz .py .pyc .pyo .qmd .qt .ra .ram .rar .ras .rb .rdf .rgb .rmd .roff .rpm .rs .rst .rtf
    .rtx .sass .scala .scss .sgm .sgml .sh .shar .sketch .snd .so .sql .sqlite .sqlite3 .src
    .srt .step .stl .sv4cpio .sv4crc .svelte .svg .svgz .swf .swift .t .t38 .tab .tar .taz .tbz2
    .tcl .tex .texi .texinfo .text .tfx .tgz .thmx .tif .tiff .tmp .toml .tr .trig .ts .tsv .tsx
    .ttc .ttf .txt .txz .tz .ustar .vcf .vob .vsd .vsdx .vtt .vue .war .wasm .wav .weba .webm
    .webmanifest .webp .wiz .wma .wmf .wmv .woff .woff2 .wsdl .xbm .xlb .xls .xlsb .xlsm .xlsx
    .xltm .xltx .xml .xpdl .xpm .xsl .xul .xwd .xz .yaml .yml .z .zip .zst
    """.split()  # noqa: SIM905 - as a list literal this would run to hundreds of lines
)


def is_known_extension(suffix: str) -> bool:
    """Whether a Path.suffix value (".csv", in any case) is a real file extension,
    rather than the text after a dot in a title ("Q3 v1.2 report" has the suffix
    ".2 report"; #1412)."""
    return suffix.lower() in _KNOWN_EXTENSIONS

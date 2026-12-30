"""P51B124-D: installer/Search/shortcut/uninstall/preserved data.

Re-probed before fixing (static probe 0/6, no PowerShell/cmd
on this machine; owner laptop is the Windows proof):

- Uninstall deleted the Start menu and Desktop Sangam.lnk
  whatever they opened. Only the pinned taskbar shortcut had
  the other-copy guard, so uninstalling the installed Sangam
  silently took a portable copy's shortcuts with it.
- Restoring set-aside data deleted a same-named data item in
  the install folder first. Either copy could be the newer
  one (a keep-data uninstall names both folders); the build
  scripts already refuse that shape plainly instead of
  guessing, the installer guessed and deleted.
- Installing over a Start menu/Desktop shortcut that opened
  another copy replaced it silently.
- Other files in the set-aside folder were named only when
  data was deleted; a keep-data uninstall left them (and an
  empty set-aside folder) under a clean Done.
- The build/install needed-files lists missed pieces a first
  open or first chat loads: the manifest's 512/maskable
  icons (the list named icon-512.png, which the manifest
  does not use), the default welcome artwork, the code and
  Devanagari fonts, the full Font Awesome sheet, and the
  lazy highlight/mermaid/KaTeX vendor files. A bundle
  missing one built, installed and said Done.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = "desktop/install/install-sangam.ps1"
UNINSTALL = "desktop/install/uninstall-sangam.ps1"
BUILD_PS1 = "desktop/build-desktop.ps1"
BUILD_SH = "desktop/build-desktop.sh"

NEW_NEEDED = [
    r"_internal\frontend\assets\icon-512-tile.png",
    r"_internal\frontend\assets\icon-maskable-512.png",
    r"_internal\frontend\assets\welcome\scene-lotus-dawn-768.webp",
    r"_internal\frontend\assets\fonts\JetBrainsMono-400-latin.woff2",
    r"_internal\frontend\assets\fonts\NotoSansDevanagari-Regular.woff2",
    r"_internal\frontend\assets\fonts\NotoSansDevanagari-Bold.woff2",
    r"_internal\frontend\assets\fontawesome\css-all.min.css",
    r"_internal\frontend\js\vendor\highlight.min.js",
    r"_internal\frontend\js\vendor\mermaid.min.js",
    r"_internal\frontend\js\vendor\katex\katex.min.js",
    r"_internal\frontend\js\vendor\katex\katex.min.css",
]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _needed_ps1(src):
    return set(re.findall(r'"(_internal\\[^"]+)"', src))


def test_uninstall_keeps_other_copy_start_and_desktop_shortcuts():
    src = _read(UNINSTALL)
    loop = src[src.index('while removing the shortcuts'):]
    loop = loop[:loop.index("if (-not $DesktopShortcut)")]
    # Target is read and compared before any removal, and an
    # other-copy or unreadable shortcut is kept, not deleted.
    assert loop.index("TargetPath") < loop.index("Remove-TreeItem $Shortcut")
    assert "not (Test-WithinDir $ShortcutTarget $InstallDir)" in loop
    assert "points at another copy of Sangam" in loop
    assert "could not be read, so it was left as it is" in loop
    assert loop.count("continue") >= 3  # folder, unreadable, other copy


def test_installer_refuses_both_copies_of_same_data_item():
    src = _read(INSTALL)
    # Refusal is in the preflight, before the copy stage, and
    # names both folders with the one plain next step.
    refusal = src.index("both the install folder and the set-aside folder")
    assert refusal < src.index('while copying the program files')
    assert "will not guess which copy is yours and delete the other" in src
    assert "Move one copy somewhere safe yourself" in src
    # The restore itself no longer deletes to make room.
    heal = src[src.index("Found data set aside"):]
    heal = heal[:heal.index("$MovedAside = @()")]
    assert "Remove-TreeItem $Target" not in heal
    assert "-not (Test-Path -LiteralPath $Target)" in heal


def test_installer_names_replaced_other_copy_shortcut():
    src = _read(INSTALL)
    assert "pointed at another copy of Sangam; it was replaced" in src
    warn = src.index("pointed at another copy")
    # Read before the shortcut is overwritten.
    assert warn < src.index("$Shortcut = $Shell.CreateShortcut($ShortcutPath)")


def test_uninstall_names_set_aside_other_files_when_keeping_data():
    src = _read(UNINSTALL)
    keep = src[src.index("if (-not $RemoveData -and (Test-Path"):]
    keep = keep[:keep.index("if ($RemoveData) {")]
    assert "other files were left in $PreserveDir" in keep
    assert "$script:WarningsLeft += 1" in keep
    # An empty set-aside folder is Sangam's own and goes.
    assert "PreserveDataPresent.Count -eq 0" in keep
    assert "Remove-TreeItem $PreserveDir" in keep


def test_needed_files_cover_first_open_and_first_chat_pieces():
    for rel in (INSTALL, BUILD_PS1):
        needed = _needed_ps1(_read(rel))
        for item in NEW_NEEDED:
            assert item in needed, (rel, item)
    sh = _read(BUILD_SH).replace("/", "\\")
    for item in NEW_NEEDED:
        assert item in sh, item


def test_needed_files_lists_agree_across_build_and_install():
    install = _needed_ps1(_read(INSTALL))
    build = _needed_ps1(_read(BUILD_PS1))
    # The installer additionally names the exe itself.
    assert install - {"Sangam.exe"} - build == set()
    assert build - install == set()
    sh = _read(BUILD_SH)
    sh_needed = {
        m.replace("/", "\\")
        for m in re.findall(r"dist/Sangam/(_internal/[^\s;\\]+)", sh)
    }
    assert sh_needed == build


def test_every_needed_file_exists_in_the_source_tree():
    # A needed name with a typo would refuse every build and
    # install; each must map to a real shipped file.
    for item in _needed_ps1(_read(INSTALL)):
        rel = item.replace("\\", "/").removeprefix("_internal/")
        if rel == "Sangam.ico":
            assert (ROOT / "desktop" / rel).is_file()
        elif rel.startswith(("frontend/", "config/", "backend/")):
            assert (ROOT / "mainfiles" / rel).is_file(), rel
        else:  # pragma: no cover - new top-level bundle piece
            raise AssertionError(rel)


def test_manifest_icons_and_lazy_vendor_files_are_needed():
    manifest = json.loads(_read("mainfiles/frontend/manifest.json"))
    needed = _needed_ps1(_read(INSTALL))
    for icon in manifest["icons"]:
        bundled = "_internal\\frontend\\" + icon["src"].replace("/", "\\")
        assert bundled in needed, icon["src"]
    markdown = _read("mainfiles/frontend/js/shared/markdown.js")
    for lazy in ("js/vendor/highlight.min.js", "js/vendor/mermaid.min.js",
                 "js/vendor/katex/katex.min.js",
                 "js/vendor/katex/katex.min.css",
                 "assets/fontawesome/css-all.min.css"):
        assert lazy in markdown
        assert "_internal\\frontend\\" + lazy.replace("/", "\\") in needed


def test_scripts_stay_ascii_crlf_and_readme_matches():
    for rel in (INSTALL, UNINSTALL, BUILD_PS1):
        raw = (ROOT / rel).read_bytes()
        raw.decode("ascii")
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    readme = _read("desktop/README.md")
    assert "shortcut that opens another copy" in readme
    assert "deletes neither copy" in readme

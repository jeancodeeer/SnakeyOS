# Third-party code

| COMPONENT | WHERE | LICENSE |
|---|---|---|
| [MicroPython](https://github.com/micropython/micropython) v1.25.0 (the Python VM, compiler, FAT driver, libm) | `vendor/micropython` (git submodule), plus the patch in `mpy/patches/` | MIT — see [`pyfs/licenses/MicroPython.txt`](pyfs/licenses/MicroPython.txt), which also ships inside the kernel image and the ISO (`/licenses`) |
| [GRUB](https://www.gnu.org/software/grub/) (boot loader, only inside the released ISO, not in this repository) | added by `grub-mkrescue` when `tools/iso.py` builds the ISO | GPL-3.0-or-later; source at gnu.org |
| [Inter](https://rsms.me/inter/) (interface) and [JetBrains Mono](https://www.jetbrains.com/lp/mono/) (code), drawn into glyph atlases by `tools/mkfont.py` | `pyos/share/fonts/*.pkf` | SIL Open Font License 1.1 — see [`pyfs/licenses/Inter.txt`](pyfs/licenses/Inter.txt) and [`pyfs/licenses/JetBrainsMono.txt`](pyfs/licenses/JetBrainsMono.txt) |
| [DejaVu fonts](https://dejavu-fonts.github.io/) (Sans, Sans Mono), the symbols the two above lack, in the same atlases | `pyos/share/fonts/*.pkf` | Bitstream Vera / DejaVu licence (free to use and redistribute) — see [`pyfs/licenses/DejaVu.txt`](pyfs/licenses/DejaVu.txt) |
| Mozilla's root certificates, via [certifi](https://github.com/certifi/python-certifi) | `pyfs/etc/ssl/certs.pem` | MPL-2.0 |
| [Wine](https://www.winehq.org/) — behaviour and tables ported to Python, no C code: special folders (`shell32/shellpath.c`), `.lnk` shortcuts and IShellLink (`shell32/shelllink.c`), the installed-programs list (`appwiz.cpl`), Winsock (`ws2_32`), and the method order of the DirectX interfaces read from Wine's headers by `tools/mkdxtables.py` | `pyos/lib/pywin/winpaths.py`, `shortcut.py`, `shelllink.py`, `install.py`, `dx_interfaces.py`, `dlls/ws2_32.py`, `dlls/directx.py` | LGPL-2.1-or-later (these files are derived works under the same licence) |
| [JeanCode](https://github.com/jeancodeeer/JeanCode) pygame client | `pyfs/lib/jeancode` | MIT, also mine |

`pyfs/lib/pygame` is an independent implementation of the pygame 2 *API* written for this kernel; it contains no code from [pygame](https://github.com/pygame/pygame) (LGPL) or SDL. "pygame" is the name of that project, used here only to say which API this follows.

The C libraries SnakeyOS used before (QuickJS, h264bsd, Helix AAC, minimp3, libwebp) are no longer in the repository: JavaScript, H.264, AAC, MP3 and WebP are now Python code in `pyos/lib/js` and `pyos/lib/media`.

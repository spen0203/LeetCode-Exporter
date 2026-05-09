# LeetCode Exporter

Export LeetCode problems to **PDF** and **HTML preview** for offline practice, plus **MOBI** when [Calibre](https://calibre-ebook.com/)'s **`ebook-convert`** is available on your **`PATH`**.

**Two scripts:** `init_pack.py` (folder + `URLs.txt`) and `build_pack.py` (everything else). Both take **positional arguments only** (no CLI flags).

## Typical workflow

**1. Initialize a pack folder and `URLs.txt`**

```bash
python init_pack.py "Array Practice"
```

Creates **`study-packs/array-practice/`** and **`URLs.txt`** with short instructions.

Pass a **path** instead of a label to choose an exact folder (slashes or `.`/`-`-prefixed paths are treated as paths):

```bash
python init_pack.py study-packs/My Exact Folder
```

If **`URLs.txt`** already exists, the script exits without overwriting it (delete the file first if you want a fresh template).

**2. Add URLs, then build**

Edit **`URLs.txt`** (one problem URL per line), then:

```bash
python build_pack.py study-packs/array-practice
```

Outputs land in the **same folder**: **`array-practice.pdf`**, **`array-practice_preview.html`**, and **`array-practice.mobi`** if MOBI conversion succeeds (see [MOBI setup](#mobi-setup-optional) below). The output basename and default book title come from the **folder name**.

The repo tracks **`study-packs/sample-pack/`** with example **`URLs.txt`** and **generated PDF, MOBI, and HTML** so you can see typical layout before running anything locally. Re-run **`build_pack.py`** on that folder after changing export CSS or logic to refresh those files for commits.

---

## Project layout

| Item | Role |
|------|------|
| **`init_pack.py`** | Init pack + **`URLs.txt`** |
| **`build_pack.py`** | Export from a pack directory |
| **`requirements.txt`** | Dependencies |
| **`study-packs/`** | Your packs (gitignored) |
| **`study-packs/sample-pack/`** | Example pack: **`URLs.txt`** plus checked-in **`sample-pack.pdf`** / **`.mobi`** / **`sample-pack_preview.html`** |

---

## Setup

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
```

### MOBI setup (optional)

PDF and HTML preview only need Python dependencies above. **MOBI** needs Calibre's command-line converter:

1. Install **Calibre** from [calibre-ebook.com/download](https://calibre-ebook.com/download) (the desktop app includes **`ebook-convert`**).
2. Confirm the tool is visible in a **new** terminal (installers sometimes update PATH only for new sessions):

   | Shell | Check |
   |-------|--------|
   | PowerShell | `Get-Command ebook-convert` |
   | Command Prompt | `where ebook-convert` |
   | bash / zsh | `which ebook-convert` |

   You should also see a version line from:

   ```bash
   ebook-convert --version
   ```

3. If those commands fail, add Calibre's application folder to your user **`PATH`** (on Windows, that is usually the directory that contains **`ebook-convert.exe`** next to the main Calibre install), then open a new terminal and retry step 2.

If **`ebook-convert`** is still missing, **`build_pack.py`** still writes **PDF** and **HTML**. It skips MOBI, prints a short note, and suggests a manual **`ebook-convert`** command (and may leave a temporary **`.epub`** you can convert yourself).

---

## Requirements

- Python 3.10+ recommended  
- Network access while fetching problems  

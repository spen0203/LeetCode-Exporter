# LeetCode Exporter

Export LeetCode problems to **PDF** and **HTML preview** for offline practice, plus **MOBI** when [Calibre](https://calibre-ebook.com/)'s **`ebook-convert`** is available on your **`PATH`**.

**Two scripts:** `init_pack.py` (folder + `URLs.txt`) and `build_pack.py` (fetch and export). `init_pack.py` only uses **positional arguments**; `build_pack.py` takes the pack directory plus **optional flags** (see [Starter code](#starter-code-optional) below).

**[`Example of final output: sample-pack.pdf`](study-packs/sample-pack/sample-pack.pdf)**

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

### Starter code (optional)

To append LeetCode’s **default editor template** for one language after each problem’s statement (PDF, HTML preview, EPUB, and MOBI), pass:

```bash
python build_pack.py study-packs/array-practice --with-code-snippets
```

Language is controlled by **`--code-lang`**, a LeetCode **`langSlug`** (default **`python3`**). Examples: **`cpp`**, **`java`**, **`javascript`**, **`typescript`**.

```bash
python build_pack.py study-packs/array-practice --with-code-snippets --code-lang cpp
```

The snippet appears **below** the problem in the same flow; long statements may still span pages before the code in PDFs. If a problem has no template for your language, **`build_pack.py`** prints a **`WARN`** line to **stderr** listing **`langSlug`** values LeetCode returned for that problem.

Use **`python build_pack.py --help`** for the full option list.

---

## Project layout

| Item | Role |
|------|------|
| **`init_pack.py`** | Init pack + **`URLs.txt`** |
| **`build_pack.py`** | Export from a pack directory; optional **`--with-code-snippets`** / **`--code-lang`** |
| **`requirements.txt`** | Dependencies |
| **`study-packs/`** | Your packs (gitignored) |
| **`study-packs/sample-pack/`** | Example pack + committed exports — see [Sample pack](#sample-pack) ([PDF](study-packs/sample-pack/sample-pack.pdf)) |

## Study Pack - Sample pack layout

The folder **`study-packs/sample-pack/`** is committed end-to-end so you can judge typography and structure **before** installing Python dependencies. The **`URLs.txt`** there is a realistic mix of link shapes the exporter accepts.

**Expected output (open without running the scripts)**

| File | What it is |
|------|----------------|
| **`URLs.txt`** | Source list for the export (four problems). |
| **[`sample-pack.pdf`](study-packs/sample-pack/sample-pack.pdf)** | Same PDF Playwright prints for any pack (fonts, headings, problem blocks). On GitHub, use this link or open the file in the repo browser to view or download. |
| **`sample-pack_preview.html`** | Single-page HTML using the same problem CSS as PDF/EPUB; open locally in a browser after cloning (`file://` or drag the file into a tab). |
| **`sample-pack.mobi`** | Kindle-oriented build from Calibre's **`ebook-convert`** (included when maintainers regenerate with MOBI available). |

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

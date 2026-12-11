# Inkwell

A minimal offline PDF editor for text, images, signatures, and page organization. No account, cloud service, API key, or internet connection is needed to use it.

## Open the app

On Windows, clone the repository, install Python 3.10 or newer, and run the following from the clone:

```powershell
python -m pip install -r requirements.txt
python setup_windows.py
```

Double-click **InkWell** on your desktop. It opens the editor in your browser without a terminal. You can move the shortcut to any folder on that computer. Run the setup command again if you move the checkout or clone it on another computer. To create the shortcut in a different folder, pass `--directory "path to folder"`.

The shortcut runs InkWell in the background at **http://127.0.0.1:8765**. Opening it again reuses the running server. To stop it, end the InkWell `pythonw.exe` process in Task Manager. For a terminal session, run `python server.py` and press `Ctrl+C` when finished. Use `python server.py --port 8766` if another app uses the default port.

After installation, the app works without internet. All scripts, styles, icons, fonts, and PDF processing are local.

## Edit a PDF

1. Click **Open PDF**, or drop a file into the workspace. A labeled sample document is available when the app starts.
2. **Organize pages:** drag thumbnails to reorder them. Right-click a thumbnail for **Move earlier**, **Move later**, **Move to beginning**, **Move to end**, or **Delete page**. Each thumbnail has a menu button for touch and keyboard use. Double-clicking a thumbnail does not remove it. At least one page must remain.
3. **Edit existing text:** choose **Edit text**, then select a text run. Change it in the properties panel or double-click it to type directly. Change the font, size, color, bold, italic, and alignment. Edits remove the original PDF text object and insert searchable replacement text.
4. **Add text:** choose **Add text** and click the page. Type into the new box. Text wraps within its width; boxes expand vertically as you type, until reaching the page edge. Resize a box to change wrapping. Original text boxes also grow wider to fit single-line edits.
5. **Add images:** choose **Add image** and select a PNG, JPEG, or WebP. Move, resize, duplicate, or replace it from the properties panel. In Select mode you can also select an existing PDF image to replace or delete it.
6. **Sign:** choose **Signature**. The supplied `Signature.jpeg` is ready with its white background removed. Click **Add to document**, then move and resize it. You can also draw a signature or choose another PNG/JPEG.
7. Click **Download PDF**. A new `filename-edited.pdf` is saved; the original file is untouched. Added content follows its original page when pages are reordered.

Undo and redo cover page order, deletion, text changes, and added content. Use `Ctrl+Z`, `Ctrl+Shift+Z`, or `Ctrl+Y`. Select a placed item and use arrow keys for small adjustments (`Shift` for larger steps), or `Delete` to remove it. Touch layouts have Undo and Redo below the editing properties.

## Privacy and limits

- The Python server binds to `127.0.0.1` and accepts same-origin browser requests. It has no cloud or external API calls.
- Documents live in memory, not an upload directory. Closing a document clears its local session. Sessions expire after one hour, and only the six most recent documents are retained. Stopping the launcher clears everything.
- The browser holds the current signature while the page is open. No document or signature is saved to browser storage. Downloaded files are saved wherever your browser normally saves downloads.
- PDFs: up to 50 MB and 500 pages. Image inputs: up to 10 MB and 30 megapixels, with local downsampling for export.
- Password-protected PDFs must be unlocked first.
- This is a fixed-layout PDF editor. Text does not flow between pages as in Word. Scanned pages and text converted to outlines need new text boxes; OCR is not included. Edited text uses one of the supported font families; unusual original fonts are approximated. Untouched objects retain their original fonts and appearance.
- Signatures are visible electronic signatures, not certificate-based digital signatures. Editing a digitally signed PDF can invalidate its existing digital signature.
- Rotated and cropped pages are supported. Original content is preserved except for the specific objects you edit or delete. Text inside reusable PDF forms is isolated to its edited page.

## Implementation and verification

Buildless HTML/CSS/JavaScript frontend, Python standard-library HTTP server, PDFium previews and object removal, and pypdf/ReportLab PDF export. No Node.js build is needed. Windows system fonts are embedded for edited text where available, with standard PDF font fallbacks on other platforms.

```powershell
python -m pytest -q
```

The 18 PDF tests cover signature coordinates, cropped and rotated pages, page deletion/reordering, actual text-object removal, nested form isolation, text/image additions, and invalid/encrypted documents. `tests/browser_qa.py` checks real thumbnail dragging, page menus, signatures, text editing/formatting, inline typing, image insertion, exported content, undo/redo, and responsive layouts. It uses Edge CDP on port 9255 and defaults to an app server on port 8771 (`INKWELL_TEST_URL` overrides the URL); optional test dependencies are `requests` and `websocket-client`.

References: [pypdf stamping](https://pypdf.readthedocs.io/en/stable/user/add-watermark.html), [PDFium Python API](https://pypdfium2.readthedocs.io/en/stable/python_api.html).

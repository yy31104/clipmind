# Roadmap

The current stable release is v1.6.2. The [local preview](docs/FIRST_VIDEO.md) focuses on finding a timestamp, controlling extraction cost and taking notes.

## Next checks

1. Observe first-time users complete [two offline tasks](docs/USER_TEST.md). Track task completion and time to the right moment. Investigate failures before adding more controls.
2. Test the Windows interactive installer on a clean machine. Verify the optional tools, screen OCR, transcription and uninstall. Review Mac signing, notarization and bundled dependencies before public downloads.
3. Extend [the search evaluation](docs/PRODUCT_MEASUREMENTS.md) to independently labeled real lectures. Report incorrect numbers, missing screen cues and cold-index cost. Software-screen change selection remains experimental.
4. Test a clean Homebrew install. Check the launcher name and release process before considering publication.

## Small contributions

These are starter tasks. Check the [issue tracker](https://github.com/yy31104/clipmind/issues) for existing work before starting.

- **Show the total upload size.** Each file already shows its size. Add a total for two or more files, exclude URL sources, update the total on removal and add a 320 px check in `scripts/check_batch_ui.py`.
- **Add a plain-text export.** Follow [the formatter example](CONTRIBUTING.md#add-a-browser-export). Test empty results, multiline OCR and Unicode. Keep the existing formats unchanged.
- **Improve keyboard help in the demo.** Document the slash shortcut and Enter action next to the search field. Verify Tab order and no horizontal scrolling at 320 px.

Contributions should work without an account or paid API.

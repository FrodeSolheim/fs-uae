PYTHON ?= python3
OUT    ?= ../../.build/icons

.PHONY: icons icons-macos-classic clean-icons clean

# Also updates the icons kept in the repository and their stamp (see README.md).
MAKE_ICONS = $(PYTHON) make_icons.py --master fs-uae-square.svg --mark fs-uae-mark.svg --app-icon icon.json --out $(OUT) --update-repository

icons:
	$(MAKE_ICONS)

# Also the macOS icons the build no longer uses (see README.md).
icons-macos-classic:
	$(MAKE_ICONS) --macos-classic

clean-icons:
	rm -rf $(OUT)

clean: clean-icons

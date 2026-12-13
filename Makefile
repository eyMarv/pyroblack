VENV := venv
PYTHON := $(VENV)/bin/python
HOST = $(shell ifconfig | grep "inet " | tail -1 | cut -d\  -f2)
TAG = v$(shell grep -E '__version__ = ".*"' pyrogram/__init__.py | cut -d\" -f2)

RM := rm -rf

.PHONY: venv clean-build clean-api clean api build tag dtag clean-docs docs

all: clean venv build
	echo Done

venv:
	$(RM) $(VENV)
	python3 -m venv $(VENV)
	$(PYTHON) -m pip install -U pip wheel setuptools
	$(PYTHON) -m pip install -U -e .[docs]
	@echo "Created venv with $$($(PYTHON) --version)"

clean-build:
	$(RM) *.egg-info build dist

clean-docs:
	# Only wipe generated docs trees. Hand-written enums under
	# docs/source/api/enums/ are tracked in git and must not be deleted.
	$(RM) docs/build
	$(RM) docs/source/api/bound-methods docs/source/api/methods docs/source/api/types docs/source/telegram

clean-api:
	$(RM) pyrogram/errors/exceptions pyrogram/raw/all.py pyrogram/raw/base pyrogram/raw/functions pyrogram/raw/types

clean:
	make clean-build
	make clean-api

api:
	cd compiler/api && ../../$(PYTHON) compiler.py
	cd compiler/errors && ../../$(PYTHON) compiler.py

api-preview:
	cd compiler/api && PYROBLACK_EXPERIMENTAL_SCHEMA=1 ../../$(PYTHON) compiler.py
	cd compiler/errors && ../../$(PYTHON) compiler.py

verify-api:
	@set -e; export SOURCE_DATE_EPOCH=0; tmp=$$(mktemp -d); trap "rm -rf $$tmp" EXIT; \
	$(MAKE) api >/dev/null; \
	find pyrogram/raw -type f -print0 | sort -z | xargs -0 sha256sum > $$tmp/stable.1; \
	$(MAKE) api >/dev/null; \
	find pyrogram/raw -type f -print0 | sort -z | xargs -0 sha256sum > $$tmp/stable.2; \
	diff -u $$tmp/stable.1 $$tmp/stable.2; \
	$(MAKE) api-preview >/dev/null; \
	find pyrogram/raw -type f -print0 | sort -z | xargs -0 sha256sum > $$tmp/preview.1; \
	$(MAKE) api-preview >/dev/null; \
	find pyrogram/raw -type f -print0 | sort -z | xargs -0 sha256sum > $$tmp/preview.2; \
	diff -u $$tmp/preview.1 $$tmp/preview.2; \
	$(MAKE) api >/dev/null

docs-live:
	make clean-docs
	make api
	cd docs/compiler && ../../$(PYTHON) compiler.py
	$(VENV)/bin/sphinx-autobuild \
		--watch pyrogram --watch docs/resources \
		-b html "docs/source" "docs/build/html" -j auto

docs:
	make clean-docs
	cd docs/compiler && ../../$(PYTHON) compiler.py
	$(VENV)/bin/sphinx-build \
		-b html "docs/source" "docs/build/html" -j auto

build: clean api docs
	echo Build

tag:
	git tag $(TAG)
	git push origin $(TAG)

dtag:
	git tag -d $(TAG)
	git push origin -d $(TAG)

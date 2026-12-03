PYTHON ?= python3
# The Bandicoot folder for the install targets. When it is empty, install.sh
# looks at $BANDICOOT_HOME and then for bcoot on PATH.
BANDICOOT ?=

.PHONY: test test-python test-install install uninstall check clean

test: test-python test-install

test-python:
	cd tests && $(PYTHON) -m unittest discover -s . -v

test-install:
	bash tests/test_install.sh

install:
	./install.sh $(BANDICOOT)

uninstall:
	./install.sh --uninstall $(BANDICOOT)

check:
	./install.sh --check $(BANDICOOT)

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +

PYTHON ?= /usr/bin/python3

.PHONY: test check run package install-user uninstall-user install-system uninstall-system

test check:
	$(PYTHON) -m compileall -q tmxdrv tmxgui
	$(PYTHON) -m unittest discover -s tests -v

run:
	$(PYTHON) -m tmxgui

package:
	./packaging/build-release.sh

install-user:
	./install.sh --user

uninstall-user:
	./uninstall.sh --user

# Run as root: sudo make install-system
install-system:
	./install.sh --system --enable-service

uninstall-system:
	./uninstall.sh --system

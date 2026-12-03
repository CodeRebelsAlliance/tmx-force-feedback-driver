PYTHON ?= /usr/bin/python3
USER_LIB ?= $(HOME)/.local/share/tmxdrv
USER_BIN ?= $(HOME)/.local/bin
USER_UNIT ?= $(HOME)/.config/systemd/user

.PHONY: test check install-user uninstall-user install-system uninstall-system

test check:
	$(PYTHON) -m compileall -q tmxdrv
	$(PYTHON) -m unittest discover -s tests -v

install-user:
	install -d $(USER_LIB)/tmxdrv $(USER_BIN) $(USER_UNIT)
	install -m 0644 tmxdrv/*.py $(USER_LIB)/tmxdrv/
	printf '#!/bin/sh\nPYTHONPATH="%s$${PYTHONPATH:+:$$PYTHONPATH}" exec %s -m tmxdrv "$$@"\n' "$(USER_LIB)" "$(PYTHON)" > $(USER_BIN)/tmx-init
	chmod 0755 $(USER_BIN)/tmx-init
	install -m 0644 systemd/tmx-init.user.service $(USER_UNIT)/tmx-init.service
	@echo "Installed user files."
	@echo "Enable with: systemctl --user daemon-reload && systemctl --user enable --now tmx-init.service"

uninstall-user:
	rm -f $(USER_BIN)/tmx-init $(USER_UNIT)/tmx-init.service
	rm -rf $(USER_LIB)
	@echo "Removed user files. Run: systemctl --user daemon-reload"

# Run as root: sudo make install-system
install-system:
	install -d /usr/local/lib/tmxdrv/tmxdrv /usr/local/bin /usr/local/share/doc/tmxdrv
	install -d /etc/systemd/system /etc/udev/rules.d
	install -m 0644 tmxdrv/*.py /usr/local/lib/tmxdrv/tmxdrv/
	printf '#!/bin/sh\nPYTHONPATH="/usr/local/lib/tmxdrv$${PYTHONPATH:+:$$PYTHONPATH}" exec %s -m tmxdrv "$$@"\n' "$(PYTHON)" > /usr/local/bin/tmx-init
	chmod 0755 /usr/local/bin/tmx-init
	install -m 0644 systemd/tmx-init.service /etc/systemd/system/tmx-init.service
	install -m 0644 udev/99-tmx-init.rules /etc/udev/rules.d/99-tmx-init.rules
	install -m 0644 README.md /usr/local/share/doc/tmxdrv/README.md
	install -m 0644 docs/PROTOCOL.md /usr/local/share/doc/tmxdrv/PROTOCOL.md
	install -m 0644 docs/TESTLOG.md /usr/local/share/doc/tmxdrv/TESTLOG.md
	@echo "Installed system files."
	@echo "Reload udev: udevadm control --reload-rules && udevadm trigger --subsystem-match=usb"
	@echo "Enable with: systemctl daemon-reload && systemctl enable --now tmx-init.service"

uninstall-system:
	rm -f /usr/local/bin/tmx-init
	rm -rf /usr/local/lib/tmxdrv /usr/local/share/doc/tmxdrv
	rm -f /etc/systemd/system/tmx-init.service /etc/udev/rules.d/99-tmx-init.rules
	@echo "Removed system files. Run: systemctl daemon-reload; udevadm control --reload-rules"

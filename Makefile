PKG_FILES +=	qgis_etri/metadata.txt
PKG_FILES +=	qgis_etri/__init__.py
PKG_FILES +=	qgis_etri/etri_plugin.py
PKG_FILES +=	qgis_etri/graphic.py
PKG_FILES +=	qgis_etri/layer.py
PKG_FILES +=	qgis_etri/main.py
PKG_FILES +=	qgis_etri/qgis_utils.py
PKG_FILES +=	qgis_etri/table.py
PKG_FILES +=	qgis_etri/xml_utils.py

PKG_FILES +=	qgis_etri/mcda/__init__.py
PKG_FILES +=	qgis_etri/mcda/electre_tri.py
PKG_FILES +=	qgis_etri/mcda/generate.py
PKG_FILES +=	qgis_etri/mcda/types.py
PKG_FILES +=	qgis_etri/mcda/xml_writer.py

PKG_FILES +=	qgis_etri/ui/__init__.py
PKG_FILES +=	qgis_etri/ui/main_window.ui

PKG_FILES +=	qgis_etri/images/etri.png
PKG_FILES +=	qgis_etri/images/etri.svg
PKG_FILES +=	qgis_etri/images/min.svg
PKG_FILES +=	qgis_etri/images/plus.svg

# Files from the root directory put under $(PLUGINNAME) in the zip file
PLUGIN_ROOT_FILES +=	LICENSE
PLUGIN_ROOT_FILES +=	README

QGIS ?= 3
QGISDIR ?= $(HOME)/.local/share/QGIS/QGIS$(QGIS)/profiles/default
PLUGINSDIR = $(QGISDIR)/python/plugins
PLUGINNAME = qgis_etri
BUILDDIR = build
REMOTE ?= origin
VERSION := $(shell sed -n 's/^version=//p' $(PLUGINNAME)/metadata.txt)
ZIPFILE = qgis-etri_$(VERSION).zip

all: zip

clean:
	find . -name '*.pyc' -exec rm --force {} +

mrproper: clean
	rm -rf $(BUILDDIR) $(PLUGINNAME)*.zip qgis-etri*.zip

zip:
	rm -rf $(BUILDDIR) $(ZIPFILE)
	zip -9v $(ZIPFILE) $(PKG_FILES)
	mkdir -p $(BUILDDIR)/$(PLUGINNAME)
	cp -p $(PLUGIN_ROOT_FILES) $(BUILDDIR)/$(PLUGINNAME)
	cd $(BUILDDIR) && zip -9v ../$(ZIPFILE) $(PLUGIN_ROOT_FILES:%=$(PLUGINNAME)/%)
	rm -rf $(BUILDDIR)

release: zip
	git tag v$(VERSION)
	git push $(REMOTE) v$(VERSION)
	gh release create v$(VERSION) $(ZIPFILE) --verify-tag --title "v$(VERSION)" --generate-notes

link: uninstall
	mkdir -p $(PLUGINSDIR)
	ln -s $(CURDIR)/$(PLUGINNAME) $(PLUGINSDIR)/$(PLUGINNAME)

unlink: uninstall

install: zip uninstall
	mkdir -p $(PLUGINSDIR)
	unzip -q $(ZIPFILE) -d $(PLUGINSDIR)

uninstall:
	rm -Rf $(PLUGINSDIR)/$(PLUGINNAME)

test:
	python -m pytest

check: flake8 bandit

flake8:
	flake8 $(PLUGINNAME)

bandit:
	bandit -r -q $(PLUGINNAME)

.PHONY: all clean mrproper zip release link unlink install uninstall test
.PHONY: check flake8 bandit

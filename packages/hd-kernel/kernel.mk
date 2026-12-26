# The build of a HyprDebian kernel, for the Makefile of the package directory of a kernel, which
# sets these and then includes this file:
#
#   PACKAGE   the package that depends on the kernel and its ZFS module; the package directory
#             has its control file in deb/$(PACKAGE)/control and its man page in
#             man/$(PACKAGE).7
#   TAG       what the release of the kernel has in front of its build part:
#             <x.y.z>+debNN-$(TAG)-<id>-<key>-amd64, see build-kernel.sh
#   KEEP      the file of the package directory with the modules that the kernel keeps of the
#             config of Debian, see build-kernel.sh; empty to keep them all
#
# The package directory also has the version of its packages in version.json. build-kernel.sh,
# next to this file, does the work, with the templates of the package of the ZFS module in
# deb/zfs-modules next to it. The Makefile of hd-kernel describes the targets.

# The directory of this file, of build-kernel.sh.
KERNEL_SRC := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BUILD := build
PYTHON := python3

SUITES := trixie unstable
HD_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("version.json")); print("%d.%d" % (v["major"], v["minor"]))')
# The modules of the test build, as lsmod prints them.
LSMOD := ../../local-testvm/lsmod-test.txt
JOBS := $(shell nproc)
MEMORY := $(shell echo $$(( $(JOBS) * 5 / 8 )))g
HD_KERNEL_CACHE ?=
# The work of the kernels of every package, a directory per suite, see
# build-kernel.sh: the sources of the suite, which they share, and the kernel
# tree of each package; and the ccache, for every suite. Outside the package directory, so that a
# build server can keep it outside a checkout that it cleans.
HD_KERNEL_WORK ?= $(KERNEL_SRC)/$(BUILD)/work
# The largest size of the ccache of the compiler, in HD_KERNEL_WORK/ccache,
# which the kernels of every package and suite share.
CCACHE_SIZE := 64G

include $(KERNEL_SRC)/../../buildenv/buildenv.mk

.PHONY: deb deb-path sources test-build clean $(addprefix deb-,$(SUITES)) $(addprefix sources-,$(SUITES))
# One suite at a time, also under make -j of the Makefile in the root: each
# build already runs JOBS jobs and takes up to MEMORY.
.NOTPARALLEL:

deb: $(addprefix deb-,$(SUITES))

# Runs build-kernel.sh in the mode $(1) for the suite $(2), with the work of
# the suite in HD_KERNEL_WORK, the tree of the build in its directory $(4) and
# the packages into $(BUILD)/$(3), in a container of the build image of the
# suite, hd-build:<suite> of buildenv/Dockerfile, which it builds first. The
# Dockerfile is mounted too, as the release has the shared layer of it in its
# sha256. Neither the image build nor the prune prints anything but errors, as
# make sources prints only the versions.
define run
	mkdir -p $(HD_KERNEL_WORK)/$(2) $(HD_KERNEL_WORK)/ccache $(BUILD)/$(3)
	$(call build-image,$(2))
	$(call in-build,$(2), \
		--memory $(MEMORY) --memory-swap $(MEMORY) \
		-e MODE=$(1) \
		-e SUITE=$(2) \
		-e PACKAGE=$(PACKAGE) \
		-e TAG=$(TAG) \
		-e KEEP=$(KEEP) \
		-e TREE=$(4) \
		-e HD_VERSION=$(HD_VERSION) \
		-e JOBS=$(JOBS) \
		-e CCACHE_SIZE=$(CCACHE_SIZE) \
		-e HOST_UID=$$(id -u) \
		-e HOST_GID=$$(id -g) \
		-v $(KERNEL_SRC):/src:ro \
		-v $(BUILDENV_SRC)/Dockerfile:/Dockerfile:ro \
		-v $(CURDIR):/package:ro \
		-v $(abspath $(LSMOD)):/lsmod:ro \
		-v $(abspath $(HD_KERNEL_WORK))/$(2):/work \
		-v $(abspath $(HD_KERNEL_WORK))/ccache:/ccache \
		-v $(CURDIR)/$(BUILD)/$(3):/out \
		$(if $(HD_KERNEL_CACHE),-v $(abspath $(HD_KERNEL_CACHE)):/cache), \
		bash /src/build-kernel.sh)
endef

$(addprefix deb-,$(SUITES)): deb-%:
	$(if $(HD_KERNEL_CACHE),mkdir -p $(HD_KERNEL_CACHE))
	$(call run,full,$*,$*,$(PACKAGE))

deb-path:
	@for suite in $(SUITES); do \
		for deb in $(BUILD)/$$suite/*.deb; do \
			if [ -f "$$deb" ]; then \
				echo "$$suite:$$deb"; \
			fi; \
		done; \
	done

sources: $(addprefix sources-,$(SUITES))

$(addprefix sources-,$(SUITES)): sources-%:
	$(call run,sources,$*,$*,$(PACKAGE))

test-build:
	$(call run,test,unstable,test,$(PACKAGE)-test)

clean:
	rm -rf $(BUILD)

COMPILER = g++
CC       = gcc
CXXFLAGS = -O2 -std=c++17 -MMD -MP -Wall -Wextra -Winit-self -Wno-unused-parameter -Wfloat-equal
CFLAGS   = -O2 -lpthread
LDFLAGS  = 
LIBS     = -ldl -lzmq -lyaml-cpp -lm -lstdc++ -lpthread
LIBS_RP  = -lrt -lrp -lrp-hw -lrp-hw-calib -lrp-hw-profiles -lrp-gpio \
			 -lrp-i2c -lrp-hw-can -li2c -lsocketcan
OBJDIR   = obj
SRCDIR   = src
BINDIR   = bin
SOURCES  = src/config.cpp src/modelname.cpp src/led.cpp src/stoppablethread.cpp src/gnssthread.cpp
OBJECTS  = $(patsubst $(SRCDIR)/%.cpp, $(OBJDIR)/%.o, $(SOURCES))

# Red Pitaya SDK location. Override on the command line or in the environment
# when the SDK is installed somewhere else.
RP_ROOT ?= /opt/redpitaya

# Prefixes for dependencies that are not on the default search path, such as
# Homebrew formulae on macOS. Leave them empty when the system already provides
# the libraries, or pass e.g. YAML_CPP_PREFIX=$(brew --prefix yaml-cpp).
YAML_CPP_PREFIX ?=
ZMQ_PREFIX      ?=

CFLAGS += -I$(RP_ROOT)/include -I$(RP_ROOT)/include/api250-12
CXXFLAGS += -I$(RP_ROOT)/include \
			-I$(RP_ROOT)/include/api250-12 \
			$(if $(YAML_CPP_PREFIX),-I$(YAML_CPP_PREFIX)/include) \
			$(if $(ZMQ_PREFIX),-I$(ZMQ_PREFIX)/include)
LDFLAGS += -L$(RP_ROOT)/lib \
			$(if $(YAML_CPP_PREFIX),-L$(YAML_CPP_PREFIX)/lib) \
			$(if $(ZMQ_PREFIX),-L$(ZMQ_PREFIX)/lib)

DEPENDS  = $(OBJECTS_ALL:.o=.d)

CONFIG_ROOT=~/.rpir/config

all: bin/apicontrol bin/ringbuffer bin/trxringbuffer bin/signalprocessor

bin/apicontrol: $(OBJECTS) obj/apicontrol.o obj/ledthread.o obj/init.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS) $(LIBS_RP)

bin/ringbuffer: $(OBJECTS) obj/ringbuffer.o obj/init.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS) $(LIBS_RP)

bin/trxringbuffer: $(OBJECTS) obj/trxringbuffer.o obj/init.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS) $(LIBS_RP)

bin/signalprocessor: $(OBJECTS) obj/signalprocessor.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)

$(OBJDIR)/%.o: $(SRCDIR)/%.c
	@[ -d $(OBJDIR) ] || mkdir -p $(OBJDIR)
	$(CC) $(CFLAGS) $(INCLUDE) -o $@ -c $<

$(OBJDIR)/%.o: $(SRCDIR)/%.cpp
	@[ -d $(OBJDIR) ] || mkdir -p $(OBJDIR)
	$(COMPILER) $(CXXFLAGS) $(INCLUDE) -o $@ -c $<

bin/test-rb: $(OBJECTS) obj/test-rb.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)

bin/test-yaml: obj/test-yaml.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)

bin/test-config: obj/test-config.o obj/config.o obj/stoppablethread.o obj/led.o obj/gnssthread.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)

bin/test-decimation: obj/test-decimation.o obj/config.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS) $(LIBS_RP)
test-decimation: bin/test-decimation

bin/test-thread: obj/test-thread.o obj/stoppablethread.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)

bin/test-gnss: obj/test-gnss.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)
test-gnss: bin/test-gnss

bin/test-square: obj/test-square.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)
test-square: bin/test-square

bin/test-gnssthread: obj/test-gnssthread.o obj/gnssthread.o obj/stoppablethread.o obj/config.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)
test-gnssthread: bin/test-gnssthread

bin/test-led: obj/test-led.o obj/gnssthread.o obj/led.o obj/stoppablethread.o obj/config.o
	@[ -d $(BINDIR) ] || mkdir -p $(BINDIR)
	$(COMPILER) -o $@ $^ $(LDFLAGS) $(LIBS)
test-led: bin/test-led

test-rb: bin/test-rb

test-yaml: bin/test-yaml

test-config: bin/test-config

test-thread: bin/test-thread

clean:
	rm -f obj/* bin/*

run:
	@LD_LIBRARY_PATH=$(RP_ROOT)/lib bin/ringbuffer config/rpir.yaml

.PHONY: init
init:
	sudo apt-get update
	sudo apt-get -y upgrade
	sudo apt-get -y install libyaml-cpp-dev libzmq3-dev
	make
	make install
	make service
	make config

.PHONY: install
install:
	cp bin/* /usr/local/bin/
	pip install .

.PHONY: config
.PHONY: conf
config: conf
conf:
	mkdir -p $(CONFIG_ROOT)
	cp -r config/* $(CONFIG_ROOT)/

.PHONY: service
service:
	@sudo cp services/* /etc/systemd/system/
	@for tmpl in services/*.service; do \
		svcname=$$(basename "$$tmpl" .service); \
		bin_path=$$(which "$$svcname"); \
		if [ -z "$$bin_path" ]; then \
			echo "エラー: '$$svcname' が PATH に見つかりません" >&2; \
			exit 1; \
		fi; \
		target="/etc/systemd/system/$${svcname}.service"; \
		sudo sed -i.bak -E "s~^ExecStart[[:space:]]*=[[:space:]]*$$svcname~ExecStart=$$bin_path~" "$$target"; \
		echo "更新: $$target → ExecStart=$$bin_path"; \
	done; \
	sudo systemctl daemon-reload; \
	systemctl enable rpir-radarcontrol

.PHONY: client
client:
	mkdir -p ~/.config/systemd/user/
	cp services/rpir-filerecv.service ~/.config/systemd/user/
	EXE_PATH=$$(which rpir-filerecv) ; \
    if test -z "$$EXE_PATH"; then \
        echo "エラー: rpir-filerecv が見つかりません。" >&2 ; \
        exit 1 ; \
    fi ; \
    sed -i.bak -E "s~ExecStart\s*=.*~ExecStart=$$EXE_PATH~" \
        ~/.config/systemd/user/rpir-filerecv.service
	systemctl --user daemon-reload
	systemctl --user enable rpir-filerecv

-include $(DEPENDS)

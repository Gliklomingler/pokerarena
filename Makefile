CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra -pthread
GW_DIR := third_party/gtowizard
GW_FLAGS := -I$(GW_DIR) -I$(GW_DIR)/pdqsort -DFMT_HEADER_ONLY -w
BOTS := $(wildcard bots/*.cpp)
HEADERS := $(wildcard *.hpp bots/*.hpp)
GW_SRC := $(wildcard $(GW_DIR)/*.cpp)
GW_OBJ := $(patsubst $(GW_DIR)/%.cpp,build/gw/%.o,$(GW_SRC))
BOT_OBJ := $(patsubst bots/%.cpp,build/bots/%.o,$(BOTS))

all: arena tests data/fro116/results.txt perms

# Archives made on Windows drop the executable bit; restore it for the scripts.
perms:
	@chmod +x *.sh *.py euler/*.sbatch euler/*.py tools/*.py 2>/dev/null || true

# MIT 2017 winner's tables (~250 MB unpacked), used by the fro116 bot.
data/fro116/results.txt: third_party/fro116/data.zip
	python3 -c "import zipfile,os; z=zipfile.ZipFile('$<'); os.makedirs('data/fro116',exist_ok=True); [open('data/fro116/'+os.path.basename(n),'wb').write(z.read(n)) for n in z.namelist() if not n.endswith('/')]"

arena: build/arena.o $(BOT_OBJ) $(GW_OBJ)
	$(CXX) $(CXXFLAGS) -o $@ $^

tests: tests.cpp $(HEADERS)
	$(CXX) $(CXXFLAGS) -o $@ tests.cpp

build/arena.o: arena.cpp $(HEADERS)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -c -o $@ $<

build/bots/gtowizard.o: bots/gtowizard.cpp $(HEADERS) $(wildcard $(GW_DIR)/*.h)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) $(GW_FLAGS) -c -o $@ $<

build/bots/%.o: bots/%.cpp $(HEADERS)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -c -o $@ $<

build/gw/%.o: $(GW_DIR)/%.cpp $(wildcard $(GW_DIR)/*.h)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) $(GW_FLAGS) -c -o $@ $<

# Unit tests plus a parameter-file round trip (defaults -> file -> same values; unknown keys rejected).
check: all perms
	./tests
	./arena --print-params default > build/params_rt.cfg && ./arena --print-params build/params_rt.cfg | diff - build/params_rt.cfg
	printf 'no_such_key = 1\n' > build/bad.cfg && ! ./arena --print-params build/bad.cfg 2>/dev/null
	@echo "check passed"

clean:
	rm -rf arena tests build

.PHONY: perms all check clean

CXX ?= g++
CXXFLAGS ?= -O3 -std=c++20 -Wall -Wextra -Wpedantic -pthread
HEADERS := $(wildcard src/*.hpp)
.PHONY: all test demo bench campaign study field search arena learn timing expansion opportunity joint supply roles first recruit mobilize outbreak gates replicate declare once culture tourism reach voyage trade sources writers roster parity league evolve generations gap scales visitors resorts clock borders
all: build/frontier

build:
	mkdir -p $@

build/frontier: src/main.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) $< -o $@

build/test: tests/engine.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Isrc $< -o $@

test: build/test build/frontier
	./build/test
	python3 -m unittest discover -s tests -v

demo: build/frontier
	python3 tools/lab.py --games 100 --report --out out/demo

bench: build/frontier
	python3 tools/lab.py --games 10000 --threads 4 --paired --report

campaign: build/frontier
	python3 tools/campaign.py

study: build/frontier
	python3 tools/study.py

field: build/frontier
	python3 tools/field.py

search: build/frontier
	python3 tools/search.py

arena: build/frontier
	python3 tools/arena.py

learn: build/frontier
	python3 tools/learn.py

timing: build/frontier
	python3 tools/timing.py

expansion: build/frontier
	python3 tools/expansion.py

opportunity: build/frontier
	python3 tools/opportunity.py

joint: build/frontier
	python3 tools/joint.py

supply: build/frontier
	python3 tools/supply.py

roles: build/frontier
	python3 tools/roles.py

first: build/frontier
	python3 tools/first.py

recruit: build/frontier
	python3 tools/recruit.py

mobilize: build/frontier
	python3 tools/mobilize.py

outbreak: build/frontier
	python3 tools/outbreak.py

gates: build/frontier
	python3 tools/gates.py

replicate: build/frontier
	python3 tools/replicate.py

declare: build/frontier
	python3 tools/declare.py

once: build/frontier
	python3 tools/once.py

culture: build/frontier
	python3 tools/culture.py

tourism: build/frontier
	python3 tools/tourism.py

reach: build/frontier
	python3 tools/reach.py

voyage: build/frontier
	python3 tools/voyage.py

trade: build/frontier
	python3 tools/trade.py

sources: build/frontier
	python3 tools/sources.py

writers: build/frontier
	python3 tools/writers.py

roster: build/frontier
	python3 tools/roster.py

parity: build/frontier
	python3 tools/parity.py

league: build/frontier
	python3 tools/league.py

evolve: build/frontier
	python3 tools/evolve.py

generations: build/frontier
	python3 tools/generations.py

gap: build/frontier
	python3 tools/gap.py

scales: build/frontier
	python3 tools/scales.py

visitors:
	python3 tools/visitor_audit.py

resorts: build/frontier
	python3 tools/resorts.py

clock: build/frontier
	python3 tools/resort_clock.py

borders: build/frontier
	python3 tools/borders.py

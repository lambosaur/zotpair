# Machine-level commands only. Everything else is a pixi task: see pixi.toml.
.PHONY: help setup doctor

help:
	@echo "make setup   install the development environment and the git hooks"
	@echo "make doctor  check the machine and the repository set-up"

setup:
	@bash scripts/setup.sh

doctor:
	@bash scripts/doctor.sh

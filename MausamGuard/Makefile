# AWS SAM custom build target for MausamGuardWeatherFunction.
# Packages ONLY the Lambda handler, shared backend modules, and aws/requirements.txt
# without duplicating business logic or bundling frontend/tests/.venv assets.

.PHONY: build-MausamGuardWeatherFunction

build-MausamGuardWeatherFunction:
	mkdir -p "$(ARTIFACTS_DIR)/backend"
	cp aws/lambda_function.py "$(ARTIFACTS_DIR)/lambda_function.py"
	touch "$(ARTIFACTS_DIR)/backend/__init__.py"
	cp backend/weather_service.py "$(ARTIFACTS_DIR)/backend/weather_service.py"
	cp backend/met_norway.py "$(ARTIFACTS_DIR)/backend/met_norway.py"
	cp backend/risk.py "$(ARTIFACTS_DIR)/backend/risk.py"
	cp backend/conditions.py "$(ARTIFACTS_DIR)/backend/conditions.py"
	python3 -m pip install \
		--platform manylinux2014_x86_64 \
		--implementation cp \
		--python-version 3.12 \
		--only-binary=:all: \
		--no-compile \
		--no-cache-dir \
		-r aws/requirements.txt \
		-t "$(ARTIFACTS_DIR)"

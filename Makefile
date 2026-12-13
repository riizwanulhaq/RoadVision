.PHONY: install run test seed benchmark docker

install:
	python -m pip install -r requirements.txt

run:
	uvicorn parktraffic.app:app --host 127.0.0.1 --port 8000

test:
	python -m pytest tests -q

seed:
	python scripts/seed_demo.py

benchmark:
	python scripts/benchmark_runtime.py

docker:
	docker compose up --build

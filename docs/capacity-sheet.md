# CAVT MVP capacity sheet

This is measured hardware metadata from the development machine, not a measured load result.

| Item | Observed |
|---|---|
| OS | Linux 7.0.0, x86_64 |
| CPU | AMD Ryzen 7 7435HS, 16 logical CPUs, 8 cores |
| RAM | 7.1 GiB total |
| GPU | NVIDIA GeForce RTX 2050, 4 GiB |
| Disk | 468 GB NVMe-class volume, 338 GB available |

## MVP assumptions

- Extractive answer mode.
- PostgreSQL with exact pgvector search at hackathon scale.
- 384-dimensional multilingual-e5-small embeddings.
- Three concurrent users.
- 100+ synthetic records; 120-record generator is implemented.
- Gemini is optional and external; it is not used for the offline default.

## Run load measurement

```bash
cd backend
python -m app.load_test \
  --username demo-staff \
  --password <generated-demo-password> \
  --users 3 \
  --requests 30
```

Do not report the result unless the command ran and output was captured.

FROM python:3.12-slim

WORKDIR /app

# Install uv
RUN pip install --no-cache-dir uv

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock ./

# Install dependencies into the system Python (no venv needed inside Docker)
RUN uv pip install --system --no-cache -r pyproject.toml

# Copy the rest of the source
COPY . .

# Install the package itself
RUN uv pip install --system --no-cache -e .

CMD ["nsbot"]

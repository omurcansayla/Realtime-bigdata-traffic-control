FROM python:3.13-slim-bookworm
WORKDIR /opt/traffic
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libgl1 libx11-6 libxerces-c3.2 libproj25 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir eclipse-sumo==1.29.0
RUN apt-get update && apt-get install -y --no-install-recommends libxrender1 libxft2 libxcursor1 libxrandr2 libxi6 libxinerama1 libglu1-mesa && rm -rf /var/lib/apt/lists/*
# Keep the already downloaded SUMO and PyTorch layers cached on existing machines.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
ENV PYTHONUNBUFFERED=1
RUN find /usr/local/lib/python3.13/site-packages -type d \( -name .libs -o -name "sumo*.libs" -o -name "eclipse_sumo*.libs" \) -print > /etc/ld.so.conf.d/sumo-wheels.conf && ldconfig
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.13/site-packages/sumo_data/.libs:/usr/local/lib/python3.13/site-packages/sumo.libs:/usr/local/lib/python3.13/site-packages/eclipse_sumo.libs
# The SUMO 1.29.0 Linux wheel expects a different hash for its bundled FOX 1.6.59 library.
RUN python -c "from pathlib import Path; root=Path('/usr/local/lib/python3.13/site-packages/sumo_data/.libs'); target=root/'libFOX-1-2aae7c49.6.so.0.0.59'; matches=list(root.glob('libFOX-1-*.6.so.0.0.59')); assert target.exists() or len(matches)==1, matches; target.exists() or target.symlink_to(matches[0].name)"
RUN ldd /usr/local/lib/python3.13/site-packages/sumo/bin/sumo > /tmp/sumo-ldd.txt && \
    if grep 'not found' /tmp/sumo-ldd.txt; then exit 1; fi && sumo --version
COPY . /opt/traffic
RUN python -c "from producer.simulation import Simulation; s=Simulation('S1',42,10); s.advance([1,1,1]); print(s.finish())"

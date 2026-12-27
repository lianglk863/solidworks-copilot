# 沙箱容器镜像：python3.12 + OCP 8.0.1（_cq_shim 直连所需）+ numpy
# 构建：docker build -f docker/sandbox.Dockerfile -t sw-sandbox:py312-ocp801 .
# 运行由 pipeline/sandbox_exec.py build_docker_argv() 生成（--network=none --read-only
# --memory=1g --pids-limit=64 --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534）。
FROM python:3.12-slim

RUN pip install --no-cache-dir "cadquery-ocp==8.0.1.2.0" "numpy>=1.26"

# OCP 动态库依赖（libGL/glib/gomp/X11）；装系统库放 pip 之后以复用 pip 层缓存
ARG APT_MIRROR=deb.debian.org
RUN sed -i "s|deb.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
       libgl1 libglib2.0-0 libgomp1 libx11-6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

# 非 root 运行（与 --user 65534:65534 一致；/tmp 由 --tmpfs 挂载）
WORKDIR /work

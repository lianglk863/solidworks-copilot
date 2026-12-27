# CAD-Recode GPU 推理服务（C 路线，非商用许可 CC-BY-NC-4.0）
# 基于官方 Dockerfile（pytorch 2.5.1 + cuda12.4）裁剪：只保留推理所需依赖，
# 不执行模型生成的任何代码——服务端只返回 CadQuery 源码文本。
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-devel

RUN apt-get update && apt-get install -y git curl && rm -rf /var/lib/apt/lists/*

# 官方锁定：cadquery 指定 commit + cadquery-ocp==7.7.2（与本机 OCP 8.0.1 冲突，必须隔离）
RUN pip install --no-cache-dir \
    cadquery-ocp==7.7.2 \
    "git+https://github.com/CadQuery/cadquery.git@e99a15df3cf6a88b69101c405326305b5db8ed94" \
    transformers==4.47.1 tokenizers==0.21.0 safetensors==0.4.5 \
    huggingface-hub==0.27.0 accelerate==1.1.1 einops==0.8.0 numpy==2.2.0

WORKDIR /app
COPY extract_model_class.py server.py /app/
RUN git clone --depth 1 https://github.com/filaPro/cad-recode.git /app/cad-recode \
    && python /app/extract_model_class.py /app/cad-recode/demo.ipynb /app/cadrecode_model.py

ENV CADRECODE_MODEL_DIR=filapro/cad-recode-v1.5 \
    CADRECODE_BASE_MODEL=Qwen/Qwen2-1.5B \
    CADRECODE_PORT=8091 \
    HF_HOME=/cache/huggingface
EXPOSE 8091
CMD ["python", "-u", "/app/server.py"]

"""A parte pesada do treino (roda no Python de treino, %USERPROFILE%\\.tanya-treino\\venv). Veja treino.py.

treinar:     LoRA em 4 bits (QLoRA) por cima dos pesos originais; salva o adaptador em Treino/adaptadores/<versão>
para_ollama: junta o adaptador nos pesos, converte para GGUF (llama.cpp), põe o nome Tanya e cria tanya:<versão>
             no Ollama, com os mesmos olhos (projetor de visão) do modelo atual.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Sem "hub kernels": o transformers tentava baixar kernels prontos da internet a cada treino e travava
# no limite do HuggingFace (erro 429). PyTorch puro funciona igual, sem depender de rede.
os.environ.setdefault("USE_HUB_KERNELS", "NO")

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA))
from treino import BASES, FORA, TREINO, assinatura, ponto_de_controle, proxima_versao  # noqa: E402

PY_TREINO = FORA / "venv" / "Scripts" / "python.exe"
OLLAMA = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
COMPRESSOR = OLLAMA.parent / "lib" / "ollama" / "llama-quantize.exe"


def _no_python_de_treino(*args) -> None:
    """Chamado pelo treino.py (Python normal): roda este arquivo no Python de treino."""
    if not PY_TREINO.exists():
        raise SystemExit(f"Falta o ambiente de treino em {FORA}\\venv (veja treino.py).")
    r = subprocess.run([str(PY_TREINO), str(Path(__file__)), *map(str, args)])
    if r.returncode:
        raise SystemExit(r.returncode)


def treinar(tamanho: str = "4b", epocas: float = 3) -> None:
    _no_python_de_treino("treinar", tamanho, epocas)


def para_ollama(tamanho: str = "4b") -> None:
    _no_python_de_treino("ollama", tamanho)


# ------------------------------ daqui para baixo: só no Python de treino ------------------------------
def baixar_base(tamanho: str) -> Path:
    base = FORA / f"base-{tamanho}"
    if not (base / "config.json").exists():
        from huggingface_hub import snapshot_download

        print(f"[treino] baixando os pesos originais ({BASES[tamanho]}) uma vez só...")
        snapshot_download(BASES[tamanho], local_dir=str(base),
                          allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.jinja", "tokenizer*"])
    return base


def _parar_ollama_modelos() -> None:
    """Libera a placa de vídeo: descarrega os modelos do Ollama (o Ollama continua aberto)."""
    try:
        import urllib.request

        for nome in ("tanya", "tanya:4b", "tanya:9b"):
            req = urllib.request.Request("http://127.0.0.1:11434/api/generate", method="POST",
                                         data=json.dumps({"model": nome, "keep_alive": 0}).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30).read()
    except Exception:
        pass


def _nao_deixar_dormir() -> None:
    """Segura o PC acordado enquanto este treino roda (o Windows libera sozinho quando o processo termina)."""
    if os.name == "nt":
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # contínuo + sistema


def _carregar(base: Path, quatro_bits: bool):
    import torch
    from transformers import AutoConfig, AutoModelForCausalLM, AutoModelForImageTextToText, BitsAndBytesConfig

    cfg = AutoConfig.from_pretrained(base)
    kw = {"dtype": torch.bfloat16}
    if quatro_bits:
        kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                       bnb_4bit_compute_dtype=torch.bfloat16,
                                                       bnb_4bit_use_double_quant=True,
                                                       llm_int8_skip_modules=["visual", "lm_head"])
        kw["device_map"] = {"": 0}
    else:
        kw["device_map"] = {"": "cpu"}
    arqs = " ".join(cfg.architectures or [])
    classe = AutoModelForImageTextToText if "ConditionalGeneration" in arqs else AutoModelForCausalLM
    return classe.from_pretrained(base, **kw)


# camadas lineares da parte de LINGUAGEM (os olhos ficam como estão)
ALVOS = r".*(language_model|model\.layers).*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj|in_proj\w*|out_proj)"


def _exemplos(tok, maximo: int = int(os.getenv("TANYA_TREINO_MAX", "2048") or 2048)) -> list[dict]:
    """Tokens de cada conversa; só a resposta da Tanya conta para o aprendizado (o resto é mascarado)."""
    exs = []
    for linha in (TREINO / "caderno.jsonl").read_text(encoding="utf-8").splitlines():
        msgs = json.loads(linha)["messages"]
        prefixo = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True,
                                          enable_thinking=False)
        completo = prefixo + msgs[-1]["content"] + (tok.eos_token or "<|im_end|>")
        ids_p = tok(prefixo, add_special_tokens=False)["input_ids"]
        ids = tok(completo, add_special_tokens=False)["input_ids"][:maximo]
        rotulos = [-100] * min(len(ids_p), len(ids)) + ids[len(ids_p):]
        if any(r != -100 for r in rotulos):
            exs.append({"input_ids": ids, "labels": rotulos[:len(ids)]})
    return exs


def _treinar(tamanho: str, epocas: float) -> None:
    import torch
    from peft import (LoraConfig, get_peft_model, get_peft_model_state_dict, prepare_model_for_kbit_training,
                      set_peft_model_state_dict)
    from transformers import AutoTokenizer

    _nao_deixar_dormir()
    base = baixar_base(tamanho)
    _parar_ollama_modelos()
    tok = AutoTokenizer.from_pretrained(base)
    exs = _exemplos(tok)
    if len(exs) < 5:
        raise SystemExit("Poucos exemplos no caderno (rode treino.py --caderno e converse mais com ela).")
    print(f"[treino] {len(exs)} exemplos, {epocas} épocas, base {base.name}")
    modelo = _carregar(base, quatro_bits=True)
    modelo = prepare_model_for_kbit_training(modelo, use_gradient_checkpointing=True)
    lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules=ALVOS, task_type="CAUSAL_LM")
    modelo = get_peft_model(modelo, lora)
    modelo.print_trainable_parameters()
    otim = torch.optim.AdamW([p for p in modelo.parameters() if p.requires_grad], lr=1e-4, weight_decay=0.0)
    acumular, passos = 4, 0
    total = int(len(exs) * epocas)
    modelo.train()

    # continuar de onde parou (PC desligado, queda, travamento...)
    ponto = ponto_de_controle(tamanho)
    marca = assinatura(TREINO / "caderno.jsonl", tamanho, epocas)
    salvar_cada = max(1, int(os.getenv("TANYA_TREINO_SALVAR", "3") or 3))
    comeco = 0
    if ponto.exists():
        guardado = torch.load(ponto, map_location="cpu", weights_only=True)
        if guardado["assinatura"] == marca:
            set_peft_model_state_dict(modelo, guardado["lora"])
            otim.load_state_dict(guardado["otim"])
            comeco, passos = guardado["proximo"], guardado["passos"]
            print(f"[treino] retomando do passo {passos} (exemplo {comeco}/{total})", flush=True)
        else:
            print("[treino] o caderno mudou desde o treino parado: começo do zero.", flush=True)

    inicio = time.time()
    for i in range(comeco, total):
        ex = exs[i % len(exs)]
        ids = torch.tensor([ex["input_ids"]], device="cuda")
        rot = torch.tensor([ex["labels"]], device="cuda")
        perda = modelo(input_ids=ids, labels=rot).loss / acumular
        perda.backward()
        if (i + 1) % acumular == 0 or i + 1 == total:
            torch.nn.utils.clip_grad_norm_(modelo.parameters(), 1.0)
            otim.step()
            otim.zero_grad()
            passos += 1
            print(f"[treino] passo {passos}  exemplo {i + 1}/{total}  perda {perda.item() * acumular:.3f}  "
                  f"({time.time() - inicio:.0f}s)", flush=True)
            if passos % salvar_cada == 0 or i + 1 == total:
                ponto.parent.mkdir(parents=True, exist_ok=True)
                torch.save({"assinatura": marca, "lora": get_peft_model_state_dict(modelo),
                            "otim": otim.state_dict(), "proximo": i + 1, "passos": passos}, f"{ponto}.novo")
                os.replace(f"{ponto}.novo", ponto)  # troca de uma vez: nunca fica um arquivo pela metade
                print(f"[treino] ponto salvo no passo {passos}", flush=True)
    versao = proxima_versao(tamanho)
    destino = TREINO / "adaptadores" / versao
    modelo.save_pretrained(destino)
    (destino / "treino.json").write_text(json.dumps({
        "base": BASES[tamanho], "exemplos": len(exs), "epocas": epocas, "lora_r": 16,
        "data": time.strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False, indent=1), encoding="utf-8")
    ponto.unlink(missing_ok=True)  # terminou: o ponto de controle não serve mais
    print(f"[treino] parâmetros novos salvos em {destino}")


def _llama_cpp() -> Path:
    pasta = FORA / "llama.cpp"
    if not (pasta / "convert_hf_to_gguf.py").exists():
        print("[treino] baixando o conversor do llama.cpp (ggml-org)...")
        subprocess.run(["git", "clone", "--depth", "1", "https://github.com/ggml-org/llama.cpp", str(pasta)], check=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e", str(pasta / "gguf-py")], check=True)
    return pasta


def _ollama(tamanho: str) -> None:
    import torch
    from peft import PeftModel

    feitas = sorted((TREINO / "adaptadores").glob(f"{tamanho}-v*"), key=lambda p: p.stat().st_mtime)
    if not feitas:
        raise SystemExit("Nenhum adaptador treinado ainda (rode treino.py --treinar).")
    adaptador = feitas[-1]
    versao = adaptador.name
    base = baixar_base(tamanho)
    junto = FORA / f"junto-{versao}"
    print(f"[treino] juntando {versao} nos pesos (no processador, pode levar uns minutos)...")
    modelo = _carregar(base, quatro_bits=False)
    modelo = PeftModel.from_pretrained(modelo, adaptador).merge_and_unload()
    shutil.rmtree(junto, ignore_errors=True)  # sobra de uma tentativa anterior atrapalha a conversão
    modelo.save_pretrained(junto, safe_serialization=True)
    for arq in base.iterdir():  # tokenizer, processor, template...
        if arq.is_file() and ".safetensors" not in arq.name and not (junto / arq.name).exists():  # o índice da base também não
            shutil.copy2(arq, junto / arq.name)
    del modelo
    torch.cuda.empty_cache()

    conv = _llama_cpp()
    gguf_bruto = FORA / f"{versao}-f16.gguf"
    subprocess.run([sys.executable, str(conv / "convert_hf_to_gguf.py"), str(junto), "--outtype", "bf16",
                    "--outfile", str(gguf_bruto)], check=True)
    # nome e descrição da Tanya (sem rastro do modelo original), como no cérebro atual
    gguf = TREINO / "modelos" / f"tanya-{versao}-bf16.gguf"
    gguf.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "gguf.scripts.gguf_new_metadata", str(gguf_bruto), str(gguf),
                    "--general-name", "Tanya", "--general-description", "IA pessoal e privada do Fabio",
                    "--remove-metadata", "general.license", "--remove-metadata", "general.license.link",
                    "--remove-metadata", "general.base_model.count", "--remove-metadata", "general.tags",
                    "--remove-metadata", "general.basename", "--remove-metadata", "general.finetune",
                    "--force"], check=True)
    gguf_bruto.unlink(missing_ok=True)
    shutil.rmtree(junto, ignore_errors=True)
    # o Ollama novo não comprime GGUF sozinho: usa o compressor que vem junto dele
    pequeno = gguf.with_name(f"tanya-{versao}-q4_K_M.gguf")
    print("[treino] comprimindo para q4_K_M...")
    subprocess.run([str(COMPRESSOR), str(gguf), str(pequeno), "Q4_K_M"], check=True)
    gguf.unlink(missing_ok=True)

    # mesmo Modelfile do cérebro atual, trocando só os pesos de linguagem (os olhos continuam os mesmos)
    atual = (PASTA / "tanya" / f"Modelfile-{tamanho}").read_text(encoding="utf-8").splitlines()
    froms = [i for i, l in enumerate(atual) if l.startswith("FROM ")]
    atual[froms[0]] = f"FROM {pequeno}"
    modelfile = PASTA / "tanya" / f"Modelfile-{versao}"
    modelfile.write_text("\n".join(atual) + "\n", encoding="utf-8")
    nome = f"tanya:{versao}"
    print(f"[treino] criando {nome} no Ollama...")
    subprocess.run([str(OLLAMA), "create", nome, "-f", str(modelfile)], check=True)
    pequeno.unlink(missing_ok=True)  # o Ollama já guardou a sua cópia
    print(f"[treino] pronto: {nome}. Para usar: TANYA_MODELO={nome}")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    acao, tamanho = sys.argv[1], sys.argv[2]
    if acao == "treinar":
        _treinar(tamanho, float(sys.argv[3]) if len(sys.argv) > 3 else 3)
    elif acao == "ollama":
        _ollama(tamanho)

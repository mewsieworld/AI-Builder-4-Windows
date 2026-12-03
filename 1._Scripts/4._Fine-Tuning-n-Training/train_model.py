
import os
import sys
import json
import torch
import traceback
from pathlib import Path
from datetime import datetime

# We must set env vars BEFORE importing torch/transformers
ROOT = Path(__file__).resolve().parents[2]
DOCS_OUT = ROOT / "0._Docs_n_Output"
CONFIG_FILE = DOCS_OUT / "3._Fine-tuning-n-Training" / "training_config.json"

# Load config early for thread count
num_threads = 1
if CONFIG_FILE.exists():
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            temp_config = json.load(f)
        hw_params = temp_config.get("hardware_params", {})
        num_threads = int(hw_params.get("num_threads", 1))
        # Optional Hugging Face token (blank is fine for public models).
        # Hugging Face's libraries pick it up from HF_TOKEN.
        hf_token = str(temp_config.get("hf_token") or "").strip()
        if hf_token:
            os.environ["HF_TOKEN"] = hf_token
    except Exception:
        pass

os.environ["OMP_NUM_THREADS"] = str(num_threads)
os.environ["MKL_NUM_THREADS"] = str(num_threads)
os.environ["OPENBLAS_NUM_THREADS"] = str(num_threads)
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import torch

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(line_buffering=True)

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = DOCS_OUT / "3._Fine-tuning-n-Training" / "training_data"
OUTPUT_DIR = DOCS_OUT / "3._Fine-tuning-n-Training" / "trained_model"

def load_jsonl(path):
    rows = []
    if not path.exists():
        return rows
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return rows

def main():
    print("--- Starting Training Process ---", flush=True)
    
    from transformers import (
        AutoTokenizer,
        AutoModelForCausalLM,
        TrainingArguments,
        Trainer,
        DataCollatorForLanguageModeling
    )
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model

    if not CONFIG_FILE.exists():
        print("ERROR: Missing training_config.json", flush=True)
        return

    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        config = json.load(f)

    # Extract sections with defaults
    model_name = config.get("base_model", "Qwen/Qwen2.5-0.5B")
    tp = config.get("training_params", {})
    lp = config.get("lora_params", {})
    hp = config.get("hardware_params", {})

    print(f"Config loaded: {model_name}", flush=True)

    train_file = DATA_DIR / "train.jsonl"
    val_file = DATA_DIR / "validation.jsonl"

    print("Loading datasets...", flush=True)
    train_records = load_jsonl(train_file)
    val_records = load_jsonl(val_file)

    if not train_records:
        print("ERROR: Training dataset is empty.", flush=True)
        return
    
    print(f"Records: Train={len(train_records)}, Val={len(val_records)}", flush=True)

    # Use nested params with defaults
    max_length = int(tp.get("max_length", 512))

    print(f"Checking for local model: {model_name}...", flush=True)
    try:
        tokenizer = AutoTokenizer.from_pretrained(model_name)
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token
    except Exception as e:
        print(f"ERROR: Failed to load tokenizer: {e}", flush=True)
        return

    print("Loading model... This may take several minutes.", flush=True)
    try:
        use_bf16 = hp.get("use_bf16", False)
        use_fp16 = hp.get("use_fp16", True)
        use_cpu_only = hp.get("use_cpu_only", False)
        
        if use_cpu_only:
            dtype = torch.float32
            device_map = None
            print("Using CPU (FP32).", flush=True)
        elif use_bf16 and torch.cuda.is_available() and torch.cuda.is_bf16_supported():
            dtype = torch.bfloat16
            device_map = "auto"
            print("Using CUDA (BF16).", flush=True)
        elif use_fp16 and torch.cuda.is_available():
            dtype = torch.float16
            device_map = "auto"
            print("Using CUDA (FP16).", flush=True)
        else:
            dtype = torch.float32
            device_map = None
            print("Using CPU (FP32) fallback.", flush=True)

        load_in_4bit = hp.get("use_4bit", False)
        
        model_kwargs = {
            "dtype": dtype,
            "device_map": device_map,
            "low_cpu_mem_usage": True
        }

        if load_in_4bit and torch.cuda.is_available():
            from transformers import BitsAndBytesConfig
            model_kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=dtype,
                bnb_4bit_use_double_quant=True,
                bnb_4bit_quant_type="nf4"
            )
            model_kwargs["device_map"] = "auto"

        model = AutoModelForCausalLM.from_pretrained(model_name, **model_kwargs)
        
        if hp.get("gradient_checkpointing", False):
            model.gradient_checkpointing_enable()
            
        model.config.use_cache = False
        print("Model loaded successfully.", flush=True)
    except Exception as e:
        print(f"ERROR: Failed to load model: {e}", flush=True)
        return

    lora_config = LoraConfig(
        r=int(lp.get("lora_rank", 8)),
        lora_alpha=int(lp.get("lora_alpha", 16)),
        lora_dropout=float(lp.get("lora_dropout", 0.05)),
        target_modules=lp.get("target_modules", ["q_proj", "v_proj"]),
        bias=lp.get("bias", "none"),
        task_type=lp.get("task_type", "CAUSAL_LM")
    )

    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    def tokenize_function(examples):
        return tokenizer(
            examples["text"],
            truncation=True,
            max_length=max_length,
            padding=False
        )

    print("Tokenizing data...", flush=True)
    try:
        train_dataset = Dataset.from_list(train_records)
        train_dataset = train_dataset.map(
            tokenize_function,
            batched=True,
            remove_columns=train_dataset.column_names
        )
        print("Tokenization complete.", flush=True)
    except Exception as e:
        print(f"ERROR: Tokenization failed: {e}", flush=True)
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Configuring Trainer...", flush=True)
    
    optim_str = tp.get("optim", "adamw_torch")
    
    training_args = TrainingArguments(
        output_dir=str(OUTPUT_DIR / "checkpoints"),
        num_train_epochs=float(tp.get("epochs", 1)),
        per_device_train_batch_size=int(tp.get("batch_size", 1)),
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=int(tp.get("gradient_accumulation_steps", 8)),
        learning_rate=float(tp.get("learning_rate", 0.0002)),
        warmup_steps=int(tp.get("warmup_steps", 10)),
        weight_decay=float(tp.get("weight_decay", 0.01)),
        lr_scheduler_type=tp.get("lr_scheduler_type", "linear"),
        max_grad_norm=float(tp.get("max_grad_norm", 1.0)),
        optim=optim_str,
        adam_beta1=float(tp.get("adam_beta1", 0.9)),
        adam_beta2=float(tp.get("adam_beta2", 0.999)),
        adam_epsilon=float(tp.get("adam_epsilon", 1e-8)),
        logging_steps=int(tp.get("logging_steps", 1)),
        save_strategy="steps",
        save_steps=int(tp.get("save_steps", 100)),
        eval_strategy="no",
        fp16=hp.get("use_fp16", True) and torch.cuda.is_available() and not hp.get("use_bf16", False),
        bf16=hp.get("use_bf16", False) and torch.cuda.is_available(),
        report_to="none",
        remove_unused_columns=False,
        disable_tqdm=False,
        dataloader_num_workers=0,
        use_cpu=hp.get("use_cpu_only", False) or not torch.cuda.is_available(),
        seed=int(tp.get("seed", 42))
    )

    print("Initializing Trainer...", flush=True)
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=train_dataset,
        eval_dataset=None,
        data_collator=DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)
    )

    print("Starting training loop...", flush=True)
    try:
        trainer.train()
    except Exception as e:
        print(f"ERROR: Training failed: {e}", flush=True)
        traceback.print_exc()
        return

    adapter_path = OUTPUT_DIR / "adapter"
    print(f"Saving adapter to {adapter_path}...", flush=True)
    try:
        trainer.model.save_pretrained(adapter_path)
        tokenizer.save_pretrained(adapter_path)
        print("Training complete! Adapter saved.", flush=True)
    except Exception as e:
        print(f"ERROR: Saving failed: {e}", flush=True)

class _Tee:
    def __init__(self, stream, fp):
        self._s = stream
        self._f = fp

    def write(self, data):
        self._s.write(data)
        self._f.write(data.replace("\r\n", "\n").replace("\r", "\n"))
        self._s.flush()
        self._f.flush()
        return len(data)

    def flush(self):
        self._s.flush()
        self._f.flush()

    def __getattr__(self, name):
        return getattr(self._s, name)

def _run_with_log(log_name: str, section: str, fn) -> None:
    if os.environ.get("RUN2_LOGGED") == "1":
        fn()
        return
    
    log_path = DOCS_OUT / "5._Logs" / log_name
    log_path.parent.mkdir(parents=True, exist_ok=True)
    
    need_gap = log_path.exists() and log_path.stat().st_size > 0
    sep = "-" * 61
    started = datetime.now().isoformat(sep=" ", timespec="seconds")
    
    orig_out = sys.stdout
    orig_err = sys.stderr
    
    code = 0
    with log_path.open("a", encoding="utf-8", errors="replace") as lf:
        lf.write(("\n" if need_gap else "") + f"{sep}\n{section} - {Path(__file__).name}\n{sep}\nStarted: {started}\n")
        lf.flush()
        
        sys.stdout = _Tee(orig_out, lf)
        sys.stderr = _Tee(orig_err, lf)
        
        try:
            fn()
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
        except Exception:
            code = 1
            traceback.print_exc()
        finally:
            sys.stdout = orig_out
            sys.stderr = orig_err
            end_time = datetime.now().isoformat(sep=" ", timespec="seconds")
            with log_path.open("a", encoding="utf-8") as lf_end:
                lf_end.write(f"\nFinished: {end_time} (exit code {code})\n")

if __name__ == "__main__":
    _run_with_log("gen_n_training_log.txt", "Train", main)

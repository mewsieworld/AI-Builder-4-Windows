
from pathlib import Path
import json
import torch

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT / "4._Fine-tuning_prep" / "output"
OUTPUT_DIR = SCRIPT_DIR / "output" / "trained_model"
CONFIG_FILE = SCRIPT_DIR / "training_config.json"

def load_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows

def main():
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
        print("Missing training_config.json")
        return

    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))

    train_file = DATA_DIR / "train.jsonl"
    val_file = DATA_DIR / "validation.jsonl"

    if not train_file.exists() or not val_file.exists():
        print("Training files not found. Run RUN_PREP.bat first.")
        return

    train_records = load_jsonl(train_file)
    val_records = load_jsonl(val_file)

    if not train_records or not val_records:
        print("Training or validation file is empty.")
        return

    model_name = config["base_model"]
    max_length = int(config["max_length"])

    print(f"Loading tokenizer: {model_name}")
    tokenizer = AutoTokenizer.from_pretrained(model_name)

    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    print("Loading base model...")
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32
    )

    model.config.use_cache = False

    lora_config = LoraConfig(
        r=int(config["lora_rank"]),
        lora_alpha=int(config["lora_alpha"]),
        lora_dropout=float(config["lora_dropout"]),
        target_modules=["q_proj", "v_proj"],
        bias="none",
        task_type="CAUSAL_LM"
    )

    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    def tokenize_batch(batch):
        return tokenizer(
            batch["text"],
            truncation=True,
            max_length=max_length
        )

    train_dataset = Dataset.from_list(train_records)
    val_dataset = Dataset.from_list(val_records)

    train_dataset = train_dataset.map(
        tokenize_batch,
        batched=True,
        remove_columns=train_dataset.column_names
    )
    val_dataset = val_dataset.map(
        tokenize_batch,
        batched=True,
        remove_columns=val_dataset.column_names
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    args = TrainingArguments(
        output_dir=str(OUTPUT_DIR / "checkpoints"),
        num_train_epochs=float(config["epochs"]),
        per_device_train_batch_size=int(config["batch_size"]),
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=int(
            config["gradient_accumulation_steps"]
        ),
        learning_rate=float(config["learning_rate"]),
        logging_steps=10,
        save_strategy="epoch",
        eval_strategy="epoch",
        fp16=torch.cuda.is_available(),
        report_to="none",
        remove_unused_columns=False,
        save_total_limit=2
    )

    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=train_dataset,
        eval_dataset=val_dataset,
        data_collator=DataCollatorForLanguageModeling(
            tokenizer=tokenizer,
            mlm=False
        )
    )

    print("\nStarting fine-tuning...")
    trainer.train()

    adapter_dir = OUTPUT_DIR / "adapter"
    model.save_pretrained(adapter_dir)
    tokenizer.save_pretrained(adapter_dir)

    print("\nTraining complete.")
    print(f"Adapter saved to: {adapter_dir}")
    print("Note: This is a LoRA adapter. Keep the base model available.")

if __name__ == "__main__":
    main()

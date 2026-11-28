"""
Train CivicPulse-FastVision-v2 (MobileNetV3-Small ONNX) using Kaggle datasets:
- Positive potholes: sachinpatel21/pothole-image-dataset (primary, user-requested)
                     + deduplicated pothole samples from atulyakumar98/pothole-detection-dataset
- Normal roads:      atulyakumar98/pothole-detection-dataset (normal split)

Exports:
- backend/app/ml_models/pothole_mobilenetv3.onnx  (outputs: logits [B, 2], features [B, 576])
- backend/app/ml_models/model_metrics.json        (validation metrics, latency, road feature centroid)
"""

import hashlib
import json
import os
import random
import time
from pathlib import Path
from typing import List, Tuple

import kagglehub
import numpy as np
import onnx
import onnxruntime as ort
import torch
import torch.nn as nn
from PIL import Image, ImageOps
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

SEED = 42
random.seed(SEED)
np.random.seed(SEED)
torch.manual_seed(SEED)

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "app" / "ml_models"
OUT_DIR.mkdir(parents=True, exist_ok=True)
ONNX_PATH = OUT_DIR / "pothole_mobilenetv3.onnx"
METRICS_PATH = OUT_DIR / "model_metrics.json"


def collect_images() -> Tuple[List[Path], List[int], dict]:
    pothole_ds = Path(kagglehub.dataset_download("sachinpatel21/pothole-image-dataset"))
    normal_ds = Path(kagglehub.dataset_download("atulyakumar98/pothole-detection-dataset"))

    exts = {".jpg", ".jpeg", ".png", ".webp"}
    seen_hashes = set()
    samples: List[Tuple[Path, int]] = []
    counts = {"sachinpatel21_potholes": 0, "atulya_potholes": 0, "normal_roads": 0, "duplicates_skipped": 0}

    def add_folder(folder: Path, label: int, key: str):
        for p in sorted(folder.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts:
                try:
                    raw = p.read_bytes()
                    h = hashlib.sha256(raw).hexdigest()
                    if h in seen_hashes:
                        counts["duplicates_skipped"] += 1
                        continue
                    with Image.open(io.BytesIO(raw)) as img:
                        img.verify()
                    seen_hashes.add(h)
                    samples.append((p, label))
                    counts[key] += 1
                except Exception:
                    continue

    import io
    add_folder(pothole_ds, 1, "sachinpatel21_potholes")
    add_folder(normal_ds / "potholes", 1, "atulya_potholes")
    add_folder(normal_ds / "normal", 0, "normal_roads")

    paths = [s[0] for s in samples]
    labels = [s[1] for s in samples]
    return paths, labels, counts


class RoadDataset(Dataset):
    def __init__(self, paths: List[Path], labels: List[int], transform):
        self.paths = paths
        self.labels = labels
        self.transform = transform

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, idx: int):
        img = Image.open(self.paths[idx])
        img = ImageOps.exif_transpose(img).convert("RGB")
        return self.transform(img), self.labels[idx]


class RoadMobileNetV3(nn.Module):
    def __init__(self, pretrained: bool = True):
        super().__init__()
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        backbone = models.mobilenet_v3_small(weights=weights)
        self.features = backbone.features
        self.avgpool = backbone.avgpool
        # MobileNetV3-Small pooled dim is 576
        self.head = nn.Sequential(
            nn.Linear(576, 128),
            nn.Hardswish(),
            nn.Dropout(p=0.2),
            nn.Linear(128, 2),
        )

    def forward(self, x):
        f = self.features(x)
        pooled = self.avgpool(f).flatten(1)
        logits = self.head(pooled)
        return logits, pooled


def main():
    print("Step 1: Downloading & deduplicating Kaggle datasets...")
    paths, labels, counts = collect_images()
    print(f"Dataset summary: {counts}, total_unique={len(paths)}")

    X_train, X_val, y_train, y_val = train_test_split(
        paths, labels, test_size=0.20, random_state=SEED, stratify=labels
    )

    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.72, 1.0)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.20, hue=0.05),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    val_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    train_ds = RoadDataset(X_train, y_train, train_tf)
    val_ds = RoadDataset(X_val, y_val, val_tf)
    train_loader = DataLoader(train_ds, batch_size=32, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=32, shuffle=False, num_workers=0)

    device = torch.device("cpu")
    model = RoadMobileNetV3(pretrained=True).to(device)

    # Freeze early feature layers for fast convergence + keep last 4 blocks + head trainable
    for idx, child in enumerate(model.features.children()):
        requires = idx >= 8
        for param in child.parameters():
            param.requires_grad = requires

    pos_count = sum(y_train)
    neg_count = len(y_train) - pos_count
    class_weights = torch.tensor([len(y_train) / (2.0 * max(1, neg_count)), len(y_train) / (2.0 * max(1, pos_count))], dtype=torch.float32)
    criterion = nn.CrossEntropyLoss(weight=class_weights)
    optimizer = torch.optim.AdamW(filter(lambda p: p.requires_grad, model.parameters()), lr=7e-4, weight_decay=1e-4)
    epochs = 6
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    best_f1 = -1.0
    best_state = None

    print("Step 2: Training MobileNetV3-Small road defect classifier...")
    t0 = time.perf_counter()
    for ep in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for xb, yb in train_loader:
            optimizer.zero_grad()
            logits, _ = model(xb)
            loss = criterion(logits, yb)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(yb)
        scheduler.step()

        model.eval()
        val_probs, val_preds, val_targets = [], [], []
        with torch.no_grad():
            for xb, yb in val_loader:
                logits, _ = model(xb)
                probs = torch.softmax(logits, dim=1)[:, 1]
                preds = logits.argmax(dim=1)
                val_probs.extend(probs.numpy().tolist())
                val_preds.extend(preds.numpy().tolist())
                val_targets.extend(yb.numpy().tolist())

        acc = accuracy_score(val_targets, val_preds)
        f1 = f1_score(val_targets, val_preds)
        print(f"Epoch {ep}/{epochs} | train_loss={total_loss/len(train_ds):.4f} | val_acc={acc:.4f} | val_f1={f1:.4f}")
        if f1 >= best_f1:
            best_f1 = f1
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    train_secs = round(time.perf_counter() - t0, 2)
    if best_state:
        model.load_state_dict(best_state)
    model.eval()

    # Final validation evaluation & compute road feature centroid for OOD/non-road segregation
    val_probs, val_preds, val_targets = [], [], []
    road_embeddings = []
    with torch.no_grad():
        for xb, yb in val_loader:
            logits, feat = model(xb)
            probs = torch.softmax(logits, dim=1)[:, 1]
            preds = logits.argmax(dim=1)
            norm_feat = feat / torch.clamp(feat.norm(dim=1, keepdim=True), min=1e-6)
            road_embeddings.append(norm_feat.numpy())
            val_probs.extend(probs.numpy().tolist())
            val_preds.extend(preds.numpy().tolist())
            val_targets.extend(yb.numpy().tolist())

    all_road_emb = np.concatenate(road_embeddings, axis=0)
    road_centroid = all_road_emb.mean(axis=0)
    road_centroid = road_centroid / max(1e-6, float(np.linalg.norm(road_centroid)))
    road_sims = all_road_emb @ road_centroid
    ood_sim_p02 = float(np.percentile(road_sims, 2))
    ood_sim_min = float(road_sims.min())

    val_acc = round(float(accuracy_score(val_targets, val_preds)), 4)
    val_prec = round(float(precision_score(val_targets, val_preds)), 4)
    val_rec = round(float(recall_score(val_targets, val_preds)), 4)
    val_f1 = round(float(f1_score(val_targets, val_preds)), 4)
    val_auc = round(float(roc_auc_score(val_targets, val_probs)), 4)
    cm = confusion_matrix(val_targets, val_preds).tolist()

    print(f"Final Val Metrics: acc={val_acc}, prec={val_prec}, rec={val_rec}, f1={val_f1}, auc={val_auc}, cm={cm}")
    print(f"Road centroid similarity: p02={ood_sim_p02:.4f}, min={ood_sim_min:.4f}")

    # Step 3: Export to single self-contained ONNX file
    dummy = torch.randn(1, 3, 224, 224)
    torch.onnx.export(
        model,
        dummy,
        str(ONNX_PATH),
        export_params=True,
        opset_version=17,
        do_constant_folding=True,
        dynamo=False,
        input_names=["input"],
        output_names=["logits", "features"],
        dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}, "features": {0: "batch"}},
    )
    onnx_model = onnx.load(str(ONNX_PATH))
    onnx.checker.check_model(onnx_model)
    model_size_mb = round(ONNX_PATH.stat().st_size / (1024 * 1024), 2)

    # Step 4: Benchmark ONNX Runtime CPU latency
    sess = ort.InferenceSession(str(ONNX_PATH), providers=["CPUExecutionProvider"])
    bench_inp = np.random.randn(1, 3, 224, 224).astype(np.float32)
    for _ in range(5):
        sess.run(None, {"input": bench_inp})
    lat_ms = []
    for _ in range(40):
        st = time.perf_counter()
        sess.run(None, {"input": bench_inp})
        lat_ms.append((time.perf_counter() - st) * 1000.0)
    avg_ms = round(float(np.mean(lat_ms)), 2)

    metrics = {
        "model_name": "CivicPulse-MobileNetV3-RoadNet",
        "model_version": "2.0.0",
        "dataset": "sachinpatel21/pothole-image-dataset + atulyakumar98/pothole-detection-dataset (normal)",
        "dataset_counts": counts,
        "train_samples": len(X_train),
        "val_samples": len(X_val),
        "training_seconds_cpu": train_secs,
        "onnx_size_mb": model_size_mb,
        "cpu_inference_ms_avg": avg_ms,
        "validation_metrics": {
            "accuracy": val_acc,
            "precision": val_prec,
            "recall": val_rec,
            "f1_score": val_f1,
            "roc_auc": val_auc,
            "confusion_matrix": cm,
        },
        "ood_road_sim_p02": round(ood_sim_p02, 4),
        "ood_road_sim_min": round(ood_sim_min, 4),
        "road_centroid": [round(float(x), 6) for x in road_centroid.tolist()],
    }
    METRICS_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"Saved ONNX model ({model_size_mb} MB, avg {avg_ms} ms/img) to {ONNX_PATH}")


if __name__ == "__main__":
    main()

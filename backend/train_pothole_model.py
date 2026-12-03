"""
Train CivicPulse-MobileNetV3-RoadNet v4.0.0 (MobileNetV3-Large 5-Class Indian Civic & Road ONNX):
Classes (5):
  0: normal_road      -> Mendeley Pune India PlainRoad + atulyakumar98 normal roads
  1: pothole          -> RDD2022 India D40 + Mendeley Pune India Potholes + sachinpatel21 + atulyakumar98 + Road Issues
  2: road_damage      -> RDD2022 India Cracks (D00/D10/D20) + Road Issues (Damaged Road & Mixed Issues)
  3: garbage_dumping  -> Mendeley Pune India Garbage + Kaggle Littering/Garbage Issues
  4: non_road         -> Mendeley Pune India NonGarbage urban scenes + Vandalism + Broken Road Signs

Exports:
- backend/app/ml_models/pothole_mobilenetv3.onnx  (outputs: logits [B, 5], features [B, 960])
- backend/app/ml_models/model_metrics.json        (validation metrics, 5x5 confusion matrix, centroids)
"""

import hashlib
import io
import json
import random
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import kagglehub
import numpy as np
import onnx
import onnxruntime as ort
import torch
import torch.nn as nn
from PIL import Image, ImageOps
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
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

CLASS_NAMES = ["normal_road", "pothole", "road_damage", "garbage_dumping", "non_road"]
NUM_CLASSES = len(CLASS_NAMES)
CLASS_TO_IDX = {name: i for i, name in enumerate(CLASS_NAMES)}


def _resolve_road_issues_dataset() -> Path:
    short_dir = Path(r"D:\kaggle_road_ds\data")
    if short_dir.exists() and (short_dir / "Road Issues").exists():
        return short_dir
    dl = Path(kagglehub.dataset_download("programmerrdai/road-issues-detection-dataset"))
    return dl / "data" if (dl / "data").exists() else dl


def _check_clean_image(raw: bytes, reject_cutouts: bool = True) -> Tuple[bool, float]:
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            w, h = img.size
            if w < 96 or h < 96:
                return False, 999.0
            if not reject_cutouts:
                return True, 0.0
            arr = np.asarray(img, dtype=np.float32)
            if arr.mean() < 28.0:
                return False, 999.0
            gray = arr.mean(axis=2)
            bh, bw = max(1, h // 12), max(1, w // 12)
            flat_blocks = 0
            for r in range(12):
                for c in range(12):
                    blk = gray[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw]
                    if blk.std() < 1.8:
                        flat_blocks += 1
            flat_frac = flat_blocks / 144.0
            dark_frac = float((gray <= 8.0).mean())
            if flat_frac > 0.04 or dark_frac > 0.06:
                return False, 999.0
            return True, flat_frac + dark_frac
    except Exception:
        return False, 999.0


class RandomPavementTint:
    """Apply subtle RGB lighting/temperature variation so monochrome & color damage generalize uniformly."""

    def __init__(self, p: float = 0.40):
        self.p = p

    def __call__(self, img: Image.Image) -> Image.Image:
        if random.random() > self.p:
            return img
        arr = np.asarray(img, dtype=np.float32)
        gains = np.array(
            [random.uniform(0.90, 1.10), random.uniform(0.92, 1.08), random.uniform(0.88, 1.12)],
            dtype=np.float32,
        )
        bias = np.array(
            [random.uniform(-6, 8), random.uniform(-6, 6), random.uniform(-8, 6)],
            dtype=np.float32,
        )
        return Image.fromarray(np.clip(arr * gains + bias, 0, 255).astype(np.uint8))


def collect_grouped_samples() -> Tuple[List[Path], List[int], List[Path], List[int], dict]:
    pothole_ds = Path(kagglehub.dataset_download("sachinpatel21/pothole-image-dataset"))
    normal_ds = Path(kagglehub.dataset_download("atulyakumar98/pothole-detection-dataset"))
    road_issues_ds = _resolve_road_issues_dataset()
    mendeley_ds = Path(r"D:\mendeley_india_ds")
    rdd_crops_ds = Path(r"D:\rdd_india_crops")

    exts = {".jpg", ".jpeg", ".png", ".webp"}
    seen_hashes = set()
    counts = defaultdict(int)
    grouped: Dict[Tuple[int, str], List[Tuple[float, Path, str]]] = defaultdict(list)

    def scan_folder(
        folder: Path,
        class_name: str,
        source_key: str,
        source_prefix: str,
        reject_cutouts: bool = True,
        max_unique_groups: Optional[int] = None,
        max_per_group: int = 2,
    ):
        if not folder.exists():
            print(f"Warning: folder not found {folder}")
            return
        label_idx = CLASS_TO_IDX[class_name]
        local_groups: Dict[str, List[Tuple[float, Path]]] = defaultdict(list)

        for p in sorted(folder.rglob("*")):
            if not (p.is_file() and p.suffix.lower() in exts):
                continue
            raw = p.read_bytes()
            h = hashlib.sha256(raw).hexdigest()
            if h in seen_hashes:
                counts["duplicates_skipped"] += 1
                continue
            ok, sc = _check_clean_image(raw, reject_cutouts=reject_cutouts)
            if not ok:
                counts["cutouts_or_corrupt_rejected"] += 1
                continue
            seen_hashes.add(h)
            base_id = re.split(r"\.rf\.", p.name)[0]
            base_id = re.sub(r"_b\d+$", "", base_id)
            local_groups[f"{source_prefix}:{base_id}"].append((sc, p))

        group_keys = list(local_groups.keys())
        random.Random(SEED).shuffle(group_keys)
        if max_unique_groups is not None:
            group_keys = group_keys[:max_unique_groups]

        for gk in group_keys:
            items = sorted(local_groups[gk], key=lambda x: x[0])[:max_per_group]
            for sc, p in items:
                grouped[(label_idx, gk)].append((sc, p, source_key))
                counts[source_key] += 1

    # 0. Normal intact roads (Indian highways/streets + Atulya)
    scan_folder(mendeley_ds / "normal_road", "normal_road", "mendeley_india_normal", "md_norm", reject_cutouts=False, max_unique_groups=800, max_per_group=1)
    scan_folder(normal_ds / "normal", "normal_road", "atulya_normal", "at_norm", reject_cutouts=False, max_per_group=1)

    # 1. Indian & global potholes
    scan_folder(rdd_crops_ds / "pothole", "pothole", "rdd2022_india_pothole_d40", "rdd_pot", reject_cutouts=False, max_per_group=2)
    scan_folder(mendeley_ds / "pothole", "pothole", "mendeley_india_pothole", "md_pot", reject_cutouts=False, max_per_group=1)
    scan_folder(pothole_ds, "pothole", "sachinpatel21_pothole", "sp_pot", reject_cutouts=False, max_per_group=1)
    scan_folder(normal_ds / "potholes", "pothole", "atulya_pothole", "at_pot", reject_cutouts=False, max_per_group=1)
    scan_folder(road_issues_ds / "Road Issues" / "Pothole Issues", "pothole", "road_issues_pothole", "ri_pot", reject_cutouts=True, max_unique_groups=300, max_per_group=1)

    # 2. Indian road cracks & surface damage (color RDD2022 D00/D10/D20 + Road Issues Damaged/Mixed)
    scan_folder(rdd_crops_ds / "road_crack", "road_damage", "rdd2022_india_cracks", "rdd_crk", reject_cutouts=False, max_per_group=2)
    scan_folder(road_issues_ds / "Road Issues" / "Damaged Road issues", "road_damage", "road_issues_damaged", "ri_dmg", reject_cutouts=True, max_per_group=3)
    scan_folder(road_issues_ds / "Road Issues" / "Mixed Issues", "road_damage", "road_issues_mixed", "ri_mix", reject_cutouts=True, max_per_group=3)

    # 3. Indian & urban garbage dumping
    scan_folder(mendeley_ds / "garbage", "garbage_dumping", "mendeley_india_garbage", "md_garb", reject_cutouts=False, max_per_group=1)
    scan_folder(road_issues_ds / "Public Cleanliness + Environmental Issues" / "Littering Garbage on Public Places Issues", "garbage_dumping", "kaggle_garbage", "ri_garb", reject_cutouts=True, max_unique_groups=650, max_per_group=1)

    # 4. Non-road / civic background / signs / indoors / buildings
    scan_folder(mendeley_ds / "non_garbage", "non_road", "mendeley_india_non_garbage", "md_non", reject_cutouts=False, max_unique_groups=480, max_per_group=1)
    scan_folder(road_issues_ds / "Public Cleanliness + Environmental Issues" / "Vandalism Issues", "non_road", "kaggle_vandalism", "ri_van", reject_cutouts=True, max_unique_groups=350, max_per_group=1)
    scan_folder(road_issues_ds / "Road Issues" / "Broken Road Sign Issues", "non_road", "kaggle_broken_signs", "ri_sgn", reject_cutouts=True, max_unique_groups=250, max_per_group=1)

    unique_keys = list(grouped.keys())
    unique_labels = [k[0] for k in unique_keys]
    train_keys, val_keys = train_test_split(unique_keys, test_size=0.20, random_state=SEED, stratify=unique_labels)

    X_train, y_train = [], []
    for k in train_keys:
        for _, p, _ in grouped[k]:
            X_train.append(p)
            y_train.append(k[0])

    X_val, y_val = [], []
    for k in val_keys:
        best_item = sorted(grouped[k], key=lambda x: x[0])[0]
        X_val.append(best_item[1])
        y_val.append(k[0])

    counts["unique_groups_total"] = len(unique_keys)
    counts["unique_groups_train"] = len(train_keys)
    counts["unique_groups_val"] = len(val_keys)
    return X_train, y_train, X_val, y_val, dict(counts)


def _prepare_cached_256(src: Path, cache_dir: Path, h_short: str) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{h_short}.jpg"
    if cached.exists() and cached.stat().st_size > 400:
        return cached
    with Image.open(src) as img:
        img = ImageOps.exif_transpose(img).convert("RGB").resize((256, 256), Image.Resampling.BILINEAR)
        img.save(cached, format="JPEG", quality=92)
    return cached


class RoadDataset(Dataset):
    def __init__(self, paths: List[Path], labels: List[int], transform):
        self.paths = paths
        self.labels = labels
        self.transform = transform

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, idx: int):
        img = Image.open(self.paths[idx]).convert("RGB")
        return self.transform(img), self.labels[idx]


class CivicMobileNetV3Large(nn.Module):
    def __init__(self, num_classes: int = NUM_CLASSES, pretrained: bool = True):
        super().__init__()
        weights = models.MobileNet_V3_Large_Weights.DEFAULT if pretrained else None
        backbone = models.mobilenet_v3_large(weights=weights)
        self.features = backbone.features
        self.avgpool = backbone.avgpool
        self.head = nn.Sequential(
            nn.Linear(960, 256),
            nn.Hardswish(),
            nn.Dropout(p=0.25),
            nn.Linear(256, num_classes),
        )

    def forward(self, x):
        f = self.features(x)
        pooled = self.avgpool(f).flatten(1)
        logits = self.head(pooled)
        return logits, pooled


def main():
    print("Step 1: Loading RDD2022 India + Mendeley Pune India + Kaggle datasets...")
    X_train_raw, y_train, X_val_raw, y_val, counts = collect_grouped_samples()
    cache_root = Path(r"D:\v4_train_cache_256")
    print("Pre-caching 256x256 RGB frames for fast CPU epochs...", flush=True)
    X_train = [_prepare_cached_256(p, cache_root, hashlib.md5(str(p).encode()).hexdigest()[:16]) for p in X_train_raw]
    X_val = [_prepare_cached_256(p, cache_root, hashlib.md5(str(p).encode()).hexdigest()[:16]) for p in X_val_raw]
    train_class_dist = {CLASS_NAMES[i]: int(sum(1 for y in y_train if y == i)) for i in range(NUM_CLASSES)}
    val_class_dist = {CLASS_NAMES[i]: int(sum(1 for y in y_val if y == i)) for i in range(NUM_CLASSES)}
    print(f"Dataset summary: {counts}")
    print(f"Train samples ({len(X_train)}): {train_class_dist}")
    print(f"Val samples   ({len(X_val)}): {val_class_dist}")

    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.68, 1.0)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomRotation(degrees=10),
        RandomPavementTint(p=0.35),
        transforms.ColorJitter(brightness=0.22, contrast=0.22, saturation=0.22, hue=0.04),
        transforms.RandomGrayscale(p=0.22),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    val_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    train_loader = DataLoader(RoadDataset(X_train, y_train, train_tf), batch_size=48, shuffle=True, num_workers=0)
    val_loader = DataLoader(RoadDataset(X_val, y_val, val_tf), batch_size=48, shuffle=False, num_workers=0)

    model = CivicMobileNetV3Large(num_classes=NUM_CLASSES, pretrained=True).to(torch.device("cpu"))

    backbone_params = []
    for idx, child in enumerate(model.features.children()):
        requires = idx >= 10
        for param in child.parameters():
            param.requires_grad = requires
            if requires:
                backbone_params.append(param)

    class_counts = np.array([max(1, sum(1 for y in y_train if y == i)) for i in range(NUM_CLASSES)], dtype=np.float32)
    inv_sqrt = 1.0 / np.sqrt(class_counts)
    norm_weights = inv_sqrt / inv_sqrt.mean()
    print(f"Class weights: {dict(zip(CLASS_NAMES, [round(float(w), 3) for w in norm_weights]))}")

    criterion = nn.CrossEntropyLoss(weight=torch.tensor(norm_weights, dtype=torch.float32), label_smoothing=0.05)
    optimizer = torch.optim.AdamW(
        [{"params": backbone_params, "lr": 2.8e-4}, {"params": model.head.parameters(), "lr": 9.5e-4}],
        weight_decay=1e-4,
    )
    epochs = 7
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    best_score = -1.0
    best_state = None
    print("Step 2: Training MobileNetV3-Large 5-class Indian civic/road model...")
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
        val_preds, val_targets = [], []
        with torch.no_grad():
            for xb, yb in val_loader:
                logits, _ = model(xb)
                val_preds.extend(logits.argmax(dim=1).numpy().tolist())
                val_targets.extend(yb.numpy().tolist())

        acc = accuracy_score(val_targets, val_preds)
        macro_f1 = f1_score(val_targets, val_preds, average="macro")
        print(f"Epoch {ep:02d}/{epochs} | train_loss={total_loss/len(X_train):.4f} | val_acc={acc:.4f} | val_macro_f1={macro_f1:.4f}", flush=True)
        if macro_f1 >= best_score:
            best_score = macro_f1
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    train_secs = round(time.perf_counter() - t0, 2)
    if best_state:
        model.load_state_dict(best_state)
    model.eval()

    val_probs_all, val_preds, val_targets = [], [], []
    road_embeddings, non_road_embeddings = [], []

    with torch.no_grad():
        for xb, yb in val_loader:
            logits, feat = model(xb)
            probs = torch.softmax(logits, dim=1)
            norm_feat = feat / torch.clamp(feat.norm(dim=1, keepdim=True), min=1e-6)
            for idx_item, target_cls in enumerate(yb.numpy().tolist()):
                vec = norm_feat[idx_item].numpy()
                if target_cls == CLASS_TO_IDX["non_road"]:
                    non_road_embeddings.append(vec)
                elif target_cls in (CLASS_TO_IDX["normal_road"], CLASS_TO_IDX["pothole"], CLASS_TO_IDX["road_damage"]):
                    road_embeddings.append(vec)
            val_probs_all.extend(probs.numpy().tolist())
            val_preds.extend(logits.argmax(dim=1).numpy().tolist())
            val_targets.extend(yb.numpy().tolist())

    road_emb_arr = np.stack(road_embeddings, axis=0)
    road_centroid = road_emb_arr.mean(axis=0)
    road_centroid = road_centroid / max(1e-6, float(np.linalg.norm(road_centroid)))

    non_road_emb_arr = np.stack(non_road_embeddings, axis=0)
    non_road_centroid = non_road_emb_arr.mean(axis=0)
    non_road_centroid = non_road_centroid / max(1e-6, float(np.linalg.norm(non_road_centroid)))

    road_sims = road_emb_arr @ road_centroid
    non_road_sims_to_road = non_road_emb_arr @ road_centroid
    ood_sim_p02 = float(np.percentile(road_sims, 2))
    ood_sim_min = float(road_sims.min())
    non_road_sim_p95 = float(np.percentile(non_road_sims_to_road, 95))

    val_probs_np = np.asarray(val_probs_all, dtype=np.float32)
    val_acc = round(float(accuracy_score(val_targets, val_preds)), 4)
    val_prec = round(float(precision_score(val_targets, val_preds, average="macro")), 4)
    val_rec = round(float(recall_score(val_targets, val_preds, average="macro")), 4)
    val_f1 = round(float(f1_score(val_targets, val_preds, average="macro")), 4)
    val_weighted_f1 = round(float(f1_score(val_targets, val_preds, average="weighted")), 4)
    val_auc = round(float(roc_auc_score(val_targets, val_probs_np, multi_class="ovr", average="macro")), 4)
    cm = confusion_matrix(val_targets, val_preds).tolist()
    per_class = classification_report(val_targets, val_preds, target_names=CLASS_NAMES, output_dict=True)

    print(f"\nFinal Val Metrics: acc={val_acc}, macro_f1={val_f1}, weighted_f1={val_weighted_f1}, ovr_auc={val_auc}")
    print(f"Confusion Matrix {CLASS_NAMES}:\n{np.array(cm)}")
    print(f"Road centroid sim: road_p02={ood_sim_p02:.4f}, road_min={ood_sim_min:.4f}, non_road_p95={non_road_sim_p95:.4f}")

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
    onnx.checker.check_model(onnx.load(str(ONNX_PATH)))
    model_size_mb = round(ONNX_PATH.stat().st_size / (1024 * 1024), 2)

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
        "model_version": "4.0.0",
        "backbone": "MobileNetV3-Large",
        "classes": CLASS_NAMES,
        "dataset": "vidishbijalwan/rdd2022-india-pothole-d40 + Mendeley QR4Change Pune India (zndzygc3p3/2) + programmerrdai/road-issues-detection-dataset + sachinpatel21 + atulyakumar98",
        "dataset_counts": counts,
        "train_class_distribution": train_class_dist,
        "val_class_distribution": val_class_dist,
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
            "weighted_f1_score": val_weighted_f1,
            "roc_auc": val_auc,
            "confusion_matrix": cm,
            "per_class": {
                k: {
                    "precision": round(float(per_class[k]["precision"]), 4),
                    "recall": round(float(per_class[k]["recall"]), 4),
                    "f1_score": round(float(per_class[k]["f1-score"]), 4),
                    "support": int(per_class[k]["support"]),
                }
                for k in CLASS_NAMES
            },
        },
        "ood_road_sim_p02": round(ood_sim_p02, 4),
        "ood_road_sim_min": round(ood_sim_min, 4),
        "non_road_sim_to_road_p95": round(non_road_sim_p95, 4),
        "road_centroid": [round(float(x), 6) for x in road_centroid.tolist()],
        "non_road_centroid": [round(float(x), 6) for x in non_road_centroid.tolist()],
    }
    METRICS_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"Saved ONNX model v4.0.0 ({model_size_mb} MB, avg {avg_ms} ms/img) to {ONNX_PATH}")


if __name__ == "__main__":
    main()

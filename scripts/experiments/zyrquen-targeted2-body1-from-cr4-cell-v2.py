"""
TARGETED2_BODY1 experiment cell v2. Status: NOT RUN.
Supersedes zyrquen-targeted2-body1-from-cr4-cell.py from commit aac9ac2.
Run this v2 file only.

Purpose: patch body generation from BASE_CR4 after NAME60 evidence showed the
signature is not the bottleneck. This cell does not use long rename
augmentation. It trains 1 epoch on original train names/args, downweights the
signature line, and upweights body identifiers copied from args.

Safety: before any optimizer step, the cell probes batch_tensors label
alignment. If decoded labels do not contain each targeted row target text, it
aborts with TARGETED2_ALIGNMENT_FAIL and does not train.

Base: BASE_CR4 SHA-256 [STRIPPED 65 bytes]
Candidate: ZYRQUEN_CANDIDATE_CR4_TARGETED2_BODY1_BEST_UNVERIFIED.pt
Candidate is saved separately and is not promoted by this cell. BASE_CR4 is
restored in the session at the end. Checkpoint .pt files are not for GitHub.

Required Colab namespace: model, train, val, val120, replay, batch_tensors,
teacher, cr2, ev, config.
"""

import os, math, random, re, ast, collections, torch
import torch.nn.functional as F

required = ['model', 'train', 'val', 'val120', 'replay', 'batch_tensors',
            'teacher', 'cr2', 'ev', 'config']
missing = [name for name in required if name not in globals()]
assert not missing, f'MISSING_NAMESPACE {missing}'

root = globals().get('root', '/content/drive/MyDrive/ZYRQUEN_BACKUP_IMPORT_20261231')
cr4_path = root + '/ZYRQUEN_CANDIDATE_CR4_BEST_UNVERIFIED.pt'
cr4_sha = cr2.sha256_file(cr4_path)
print('TARGETED2_BASE', cr4_path)
print('TARGETED2_BASE_SHA256', cr4_sha)
assert cr4_sha == '[STRIPPED 65 bytes]'
ckpt = torch.load(cr4_path, map_location='cuda', weights_only=False)
base_state = ckpt.get('model_state_dict', ckpt.get('state_dict', ckpt))
model.load_state_dict(base_state)
model.eval()
candidate_path = root + '/ZYRQUEN_CANDIDATE_CR4_TARGETED2_BODY1_BEST_UNVERIFIED.pt'
assert not os.path.exists(candidate_path), f'TARGETED2_CANDIDATE_ALREADY_EXISTS {candidate_path}'
print('TARGETED2_CANDIDATE_PATH_FREE', candidate_path)

FAMILIES = [
    'contains_value', 'average_or_zero', 'lookup_default', 'max_or_default',
    'first_or_default', 'get_or_default', 'safe_divide', 'merge_override',
    'unique_preserve', 'flatten_once', 'count_above', 'remove_value',
    'sum_even', 'sign_label',
]
ROWS_PER_FAMILY = 12

val_funcs = {r['function_name'] for r in val}
val_prompts = {r['prompt'] for r in val}
rng = random.Random(20270101)
targeted = []
for family in FAMILIES:
    source = [r for r in train
              if r.get('family') == family
              and r.get('target', '').lstrip().startswith('def ')
              and r.get('prompt') not in val_prompts]
    rng.shuffle(source)
    source.sort(key=lambda r: r.get('function_name') in val_funcs)
    assert len(source) >= ROWS_PER_FAMILY, (family, len(source))
    for i in range(ROWS_PER_FAMILY):
        row = dict(source[i])
        row.update(id=f'targeted2_body1_{family}_{i:02d}',
                   split='targeted2_body1', tests=[], edge_tests=[])
        fn = ast.parse(row['target']).body[0]
        assert fn.name == row['function_name']
        assert [a.arg for a in fn.args.args] == list(row['args'])
        targeted.append(row)

assert len(targeted) == 168
print('TARGETED2_ROWS', len(targeted), 'families', len(FAMILIES),
      'per_family', ROWS_PER_FAMILY)
for row in targeted[:2]:
    print('TARGETED2_EXAMPLE', row['id'], row['prompt'])
    print('TARGETED2_TARGET', row['target'].replace(chr(10), '\\n'))

val12_ids = ['crv1_regression_0161', 'crv1_regression_0060', 'crv1_regression_0058',
             'crv1_regression_0006', 'crv1_refactoring_0039', 'crv1_refactoring_0006',
             'crv1_refactoring_0033', 'crv1_refactoring_0157', 'crv1_specification_0078',
             'crv1_specification_0303', 'crv1_specification_0102', 'crv1_specification_0267']
val18_ids = ['crv1_regression_0161', 'crv1_regression_0162', 'crv1_regression_0117',
             'crv1_regression_0179', 'crv1_regression_0103', 'crv1_regression_0096',
             'crv1_refactoring_0039', 'crv1_refactoring_0109', 'crv1_refactoring_0196',
             'crv1_refactoring_0150', 'crv1_refactoring_0104', 'crv1_refactoring_0020',
             'crv1_specification_0078', 'crv1_specification_0145', 'crv1_specification_0032',
             'crv1_specification_0366', 'crv1_specification_0017', 'crv1_specification_0111']
diag_ids = list(dict.fromkeys(val12_ids + val18_ids))
val_by_id = {r['id']: r for r in val}
diag = [val_by_id[i] for i in diag_ids]
diag_tasks = [ev.Task(**{k: r[k] for k in ev.Task.__dataclass_fields__ if k in r})
              for r in diag]
print('TARGETED2_DIAG_ROWS', len(diag))

def signature_stats(rows, outputs):
    name_ok = args_ok = both_ok = no_def = extended = truncated = 0
    for row in rows:
        text = outputs[row['id']]
        m = re.search(r'def\s+([A-Za-z_]\w*)\s*\(([^)]*)\)', text)
        if not m:
            no_def += 1
            continue
        gen_name = m.group(1)
        gen_args = [a.strip().split('=')[0].strip()
                    for a in m.group(2).split(',') if a.strip()]
        is_name_ok = gen_name == row['function_name']
        is_args_ok = gen_args == list(row['args'])
        if is_name_ok:
            name_ok += 1
        if is_args_ok:
            args_ok += 1
        if is_name_ok and is_args_ok:
            both_ok += 1
        if gen_name != row['function_name'] and gen_name.startswith(row['function_name']):
            extended += 1
        if gen_name != row['function_name'] and row['function_name'].startswith(gen_name):
            truncated += 1
    return name_ok, args_ok, both_ok, no_def, extended, truncated

def evaluate_targeted2(label):
    model.eval()
    f_outs = {t.id: cr2.generate_greedy(model, t.prompt, 160)
              for t in ev.FOUNDATION_TASKS}
    f_pass, _ = ev.run_suite(ev.FOUNDATION_TASKS, f_outs,
                             label=f'TARGETED2_{label}_FOUNDATION')
    d_outs = {r['id']: cr2.generate_greedy(
        model, r['prompt'], min(220, len(r['target'].encode()) + 30)) for r in diag}
    d_pass, _ = ev.run_suite(diag_tasks, d_outs,
                             label=f'TARGETED2_{label}_DIAG27')
    name_ok, args_ok, both_ok, no_def, extended, truncated = signature_stats(diag, d_outs)
    t_loss, t_acc, sig_acc = teacher(val120)
    print('TARGETED2_EVAL', label, 'foundation', f_pass, '/6',
          'diag27', d_pass, '/27', 'diag_name_ok', name_ok,
          'diag_args_ok', args_ok, 'diag_both_ok', both_ok, 'diag_no_def', no_def,
          'diag_name_extended', extended, 'diag_name_truncated', truncated, 'teacher_loss', t_loss,
          'target_acc', t_acc, 'signature_acc', sig_acc, flush=True)
    return {'foundation': f_pass, 'diag27': d_pass, 'diag_name_ok': name_ok,
            'diag_args_ok': args_ok, 'diag_both_ok': both_ok, 'diag_no_def': no_def,
            'diag_name_extended': extended, 'diag_name_truncated': truncated, 'teacher_loss': t_loss,
            'target_acc': t_acc, 'signature_acc': sig_acc}

def apply_body_weights(rows, labels, weights, targeted_count):
    weights = weights.clone().float()
    labels_cpu = labels.detach().cpu()
    for r_idx, row in enumerate(rows[:targeted_count]):
        positions = []
        raw_list = []
        for pos, tok in enumerate(labels_cpu[r_idx].tolist()):
            if tok != -100 and 0 <= tok <= 255:
                positions.append(pos)
                raw_list.append(tok)
        raw = bytes(raw_list)
        target = row['target'].strip().encode('utf-8')
        start = raw.rfind(target)
        if start < 0:
            preview = raw[:300].decode('utf-8', errors='replace')
            raise RuntimeError(
                f"TARGETED2_ALIGNMENT_FAIL row={row['id']} decoded_labels={preview!r}")
        suffix = raw[start + len(target):].strip()
        if suffix:
            raise RuntimeError(
                f"TARGETED2_ALIGNMENT_FAIL row={row['id']} suffix_after_target={suffix[:120]!r}")
        sig_end = target.find(b'\n')
        if sig_end < 0:
            raise RuntimeError(f"TARGETED2_ALIGNMENT_FAIL no_signature_newline row={row['id']}")
        for off in range(len(target)):
            weights[r_idx, positions[start + off]] = 0.25 if off <= sig_end else 1.0
        body = target[sig_end + 1:].decode('utf-8', errors='replace')
        for arg in row['args']:
            for m in re.finditer(r'\b' + re.escape(arg) + r'\b', body):
                for off in range(sig_end + 1 + m.start(), sig_end + 1 + m.end()):
                    weights[r_idx, positions[start + off]] = 3.0
        for m in re.finditer(r'\b(return|if|else|elif|for|while|in|not|and|or|try|except)\b', body):
            for off in range(sig_end + 1 + m.start(), sig_end + 1 + m.end()):
                pos = positions[start + off]
                if float(weights[r_idx, pos]) < 1.5:
                    weights[r_idx, pos] = 1.5
    return weights

probe_checked = 0
probe_first_raw = None
probe_first_weights = None
for probe_start in range(0, len(targeted), 7):
    probe_chunk = targeted[probe_start:probe_start + 7]
    probe_count = len(probe_chunk)
    if probe_count < 7:
        probe_chunk = probe_chunk + targeted[:7 - probe_count]
    probe_rows = probe_chunk + [replay[0]]
    probe_ids, probe_labels, probe_weights = batch_tensors(probe_rows)
    probe_weights = apply_body_weights(probe_rows, probe_labels, probe_weights, 7)
    if probe_first_raw is None:
        probe_first_raw = bytes([tok for tok in probe_labels[0].detach().cpu().tolist() if 0 <= tok <= 255])
        probe_first_weights = probe_weights[0]
    probe_checked += probe_count
assert probe_checked == 168, probe_checked
print('TARGETED2_PROBE_ROW', targeted[0]['id'])
print('TARGETED2_PROBE_DECODED_LABELS', repr(probe_first_raw.decode('utf-8', errors='replace')[:300]))
print('TARGETED2_ALIGNMENT_OK',
      collections.Counter([round(float(x), 2) for x in probe_first_weights.detach().cpu().tolist() if float(x) > 0]))
print('TARGETED2_ALIGNMENT_ALL_OK', probe_checked, '/', len(targeted))

base_metrics = evaluate_targeted2('BASE')
assert base_metrics['foundation'] == 6, f"TARGETED2_BASE_FOUNDATION_BROKEN {base_metrics}"
print('TARGETED2_BASE_FOUNDATION_OK 6/6')

EPOCHS, PEAK_LR = 1, 1.2e-6
steps_per_epoch = math.ceil(len(targeted) / 7)
total_steps = EPOCHS * steps_per_epoch
print('TARGETED2_PLAN epochs', EPOCHS, 'steps', total_steps, 'peak_lr', PEAK_LR)
opt = torch.optim.AdamW(model.parameters(), lr=PEAK_LR,
                        betas=(0.9, 0.95), weight_decay=0.0)
scaler = torch.amp.GradScaler('cuda')
global_step = 0

for epoch in range(1, EPOCHS + 1):
    model.train()
    epoch_rng = random.Random(20270111 + epoch)
    indices = list(range(len(targeted)))
    epoch_rng.shuffle(indices)
    foundation_order = replay[:]
    epoch_rng.shuffle(foundation_order)
    f_idx, losses = 0, []
    for start in range(0, len(indices), 7):
        global_step += 1
        if global_step <= 3:
            lr = PEAK_LR * global_step / 3
        else:
            p = (global_step - 3) / max(1, total_steps - 3)
            lr = PEAK_LR * (0.3 + 0.7 * 0.5 * (1 + math.cos(math.pi * p)))
        opt.param_groups[0]['lr'] = lr
        chunk = indices[start:start + 7]
        if len(chunk) < 7:
            chunk += indices[:7 - len(chunk)]
        rows = [targeted[i] for i in chunk] + [foundation_order[f_idx % len(foundation_order)]]
        f_idx += 1
        input_ids, labels, weights = batch_tensors(rows)
        weights = apply_body_weights(rows, labels, weights, 7)
        opt.zero_grad(set_to_none=True)
        with torch.amp.autocast('cuda', dtype=torch.float16):
            logits = cr2.logits_from_output(model(input_ids))
            per = F.cross_entropy(logits[:, :-1].float().reshape(-1, logits.size(-1)),
                                  labels[:, 1:].reshape(-1),
                                  ignore_index=-100, reduction='none')
            w = weights[:, 1:].reshape(-1)
            mask = labels[:, 1:].reshape(-1) != -100
            loss = (per * w * mask).sum() / (w * mask).sum()
        scaler.scale(loss).backward()
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(opt)
        scaler.update()
        losses.append(float(loss.detach()))
        if global_step % 6 == 0 or global_step == total_steps:
            print('TARGETED2_STEP', global_step, '/', total_steps,
                  'loss_recent', round(sum(losses[-6:]) / len(losses[-6:]), 4),
                  'lr', lr, flush=True)

post_metrics = evaluate_targeted2('EPOCH1')
print('TARGETED2_BASE_METRICS', base_metrics)
print('TARGETED2_POST_METRICS', post_metrics)

if post_metrics['foundation'] == 6:
    candidate_state = {k: v.detach().cpu().clone()
                       for k, v in model.state_dict().items()}
    out_path = candidate_path
    torch.save({'config': config, 'base_epoch': ckpt.get('epoch'),
                'base_sha256': cr4_sha,
                'model_state_dict': candidate_state,
                'targeted2_body1_base_metrics': base_metrics,
                'targeted2_body1_post_metrics': post_metrics}, out_path)
    print('TARGETED2_SAVED_NOT_PROMOTED', out_path)
    print('TARGETED2_SAVED_SIZE', os.path.getsize(out_path))
    print('TARGETED2_SAVED_SHA256', cr2.sha256_file(out_path))
else:
    print('TARGETED2_NO_CANDIDATE_SAVED_FOUNDATION_BROKEN')

model.load_state_dict(base_state)
model.eval()
print('TARGETED2_RESTORED_BASE_CR4')
print('TARGETED2_DONE_MAIN_NOT_OVERWRITTEN')

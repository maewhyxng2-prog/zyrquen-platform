"""
TARGETED1 experiment cell archived for reproducibility.

Status: FAIL, do not promote the TARGETED1 candidate.
Base: BASE_CR4, SHA-256 d565bf275b11b5a6e13cbda2ab71036133a60ecd83aa5998b19be4355e0ea412
Candidate: TARGETED1, SHA-256 d7ed8cfe48175d6d8d136f26fe3d33bacaf0f044fdcfc6daa91cd67b4715147e
Result: foundation 6/6, diag27 0/27 versus BASE_CR4 1/27.
Teacher validation120: loss 0.2558, target_acc 0.9259, signature_acc 0.9683.

This is a Colab cell, not a standalone script. It requires the CR4 session
namespace: model, train, val, val120, replay, batch_tensors, teacher, cr2,
ev, and config. Checkpoint .pt files are intentionally not stored in GitHub.
"""

import os, math, random, re, ast, torch
import torch.nn.functional as F

required = ['model', 'train', 'val', 'val120', 'replay', 'batch_tensors',
            'teacher', 'cr2', 'ev', 'config']
missing = [name for name in required if name not in globals()]
assert not missing, f'MISSING_NAMESPACE {missing}'

root = globals().get('root', '/content/drive/MyDrive/ZYRQUEN_BACKUP_IMPORT_20261231')
cr4_path = root + '/ZYRQUEN_CANDIDATE_CR4_BEST_UNVERIFIED.pt'
cr4_sha = cr2.sha256_file(cr4_path)
print('TARGETED1_BASE', cr4_path)
print('TARGETED1_BASE_SHA256', cr4_sha)
assert cr4_sha == 'd565bf275b11b5a6e13cbda2ab71036133a60ecd83aa5998b19be4355e0ea412'
ckpt = torch.load(cr4_path, map_location='cuda', weights_only=False)
base_state = ckpt.get('model_state_dict', ckpt.get('state_dict', ckpt))
model.load_state_dict(base_state)
model.eval()

NAMES = {
    'contains_value': (['entry_present', 'list_has_entry', 'check_membership_value', 'contains_target_entry'],
                       [('entries', 'wanted'), ('records', 'sought')]),
    'average_or_zero': (['mean_or_empty_result', 'average_value_or_zero', 'compute_mean_or_zero', 'average_numbers_or_zero'],
                        [('entries',), ('scores',)]),
    'lookup_default': (['fetch_value_or_fallback', 'lookup_entry_or_default', 'get_field_or_fallback', 'read_mapping_or_default'],
                       [('record_map', 'field_name', 'fallback_value'), ('data_map', 'entry_key', 'default_value')]),
    'parse_int_or': (['parse_integer_or_fallback', 'read_integer_or_default', 'convert_int_or_fallback', 'integer_value_or_default'],
                     [('raw_text', 'fallback_value'), ('input_text', 'default_value')]),
    'sign_label': (['classify_number_sign', 'sign_label_for_value', 'describe_number_sign', 'polarity_label'],
                   [('amount_value',), ('input_number',)]),
    'sum_even': (['total_of_even_values', 'sum_even_entries', 'add_even_numbers_total', 'even_values_sum'],
                 [('entries',), ('readings',)]),
    'merge_unique': (['merge_unique_entries', 'combine_entries_without_dupes', 'union_values_in_order', 'join_unique_values'],
                     [('left_entries', 'right_entries'), ('first_values', 'second_values')]),
    'merge_override': (['merge_mappings_with_override', 'overlay_mapping_values', 'combine_dicts_with_updates', 'merge_base_and_updates'],
                       [('base_values', 'update_values'), ('default_map', 'override_map')]),
    'unique_preserve': (['unique_entries_in_order', 'dedupe_values_preserve_order', 'first_occurrence_values', 'keep_first_unique_items'],
                        [('entries',), ('readings',)]),
    'first_or_default': (['first_entry_or_fallback', 'leading_value_or_default', 'head_value_or_fallback', 'first_item_or_default_value'],
                         [('entries', 'fallback_value'), ('records', 'default_value')]),
    'max_or_default': (['largest_value_or_fallback', 'maximum_entry_or_default', 'highest_value_or_fallback', 'biggest_entry_or_default'],
                       [('entries', 'fallback_value'), ('readings', 'default_value')]),
    'get_or_default': (['item_at_or_fallback', 'entry_at_index_or_default', 'value_at_position_or_fallback', 'element_at_or_default_value'],
                       [('entries', 'item_index', 'fallback_value'), ('records', 'position_index', 'default_value')]),
    'safe_divide': (['divide_values_or_fallback', 'quotient_value_or_default', 'ratio_value_or_fallback', 'safe_quotient_or_default'],
                    [('total_value', 'count_value', 'fallback_value'), ('numerator_value', 'denominator_value', 'default_value')]),
    'flatten_once': (['flatten_nested_entries', 'flatten_group_values', 'join_nested_lists_once', 'flatten_rows_one_level'],
                     [('nested_rows',), ('group_entries',)]),
    'count_above': (['count_values_above_limit', 'count_entries_exceeding', 'how_many_values_above', 'count_scores_over_limit'],
                    [('entries', 'limit_value'), ('readings', 'threshold_value')]),
    'remove_value': (['remove_matching_values', 'filter_out_entry_value', 'drop_all_matching_items', 'values_without_target'],
                     [('entries', 'removed_value'), ('records', 'target_value')]),
    'title_words': (['capitalize_heading_words', 'title_case_heading_text', 'heading_words_capitalized', 'format_title_words'],
                    [('heading_text',), ('raw_title',)]),
    'discount': (['price_after_discount_value', 'discounted_amount_value', 'apply_percent_discount', 'sale_amount_after_discount'],
                 [('amount_value', 'rate_value'), ('price_value', 'percent_value')]),
    'map_add': (['add_delta_to_each_value', 'increase_each_entry_value', 'offset_entry_values', 'add_amount_to_entries'],
                [('entries', 'delta_value'), ('readings', 'add_value')]),
    'group_by_key': (['group_records_by_field', 'bucket_entries_by_key', 'group_rows_by_value', 'collect_records_by_key'],
                     [('record_rows', 'field_name'), ('entry_records', 'key_name')]),
    'sort_by_length': (['order_words_by_length', 'sort_entries_by_size', 'shortest_entries_first', 'words_in_length_order'],
                       [('word_items',), ('name_entries',)]),
}

def rename_identifiers(text, pairs):
    for i, (old, new) in enumerate(pairs):
        text = re.sub(r'\b' + re.escape(old) + r'\b', f'__ZYR{i}__', text)
    for i, (old, new) in enumerate(pairs):
        text = text.replace(f'__ZYR{i}__', new)
    return text

val_funcs = {r['function_name'] for r in val}
val_prompts = {r['prompt'] for r in val}
targeted = []
rng = random.Random(20261231)
for family, (funcs, argsets) in NAMES.items():
    source = [r for r in train
              if r.get('family') == family and r.get('target', '').lstrip().startswith('def ')]
    rng.shuffle(source)
    assert len(source) >= 8, (family, len(source))
    for i in range(8):
        row = dict(source[i])
        new_func = funcs[i % 4]
        new_args = list(argsets[(i // 4) % 2])
        assert len(new_args) == len(row['args']), (family, row['args'], new_args)
        pairs = [(row['function_name'], new_func)] + list(zip(row['args'], new_args))
        for field in ('prompt', 'target', 'source_code'):
            if row.get(field):
                row[field] = rename_identifiers(row[field], pairs)
        row.update(id=f'targeted1_{family}_{i:02d}', function_name=new_func,
                   args=new_args, split='targeted1', tests=[], edge_tests=[])
        fn = ast.parse(row['target']).body[0]
        assert fn.name == new_func
        assert [a.arg for a in fn.args.args] == new_args
        assert new_func not in val_funcs and row['prompt'] not in val_prompts
        targeted.append(row)

assert len(targeted) == 168
print('TARGETED1_ROWS', len(targeted), 'families', len(NAMES), 'per_family', 8)
for row in targeted[:2]:
    print('TARGETED1_EXAMPLE', row['id'], row['prompt'])
    print('TARGETED1_TARGET', row['target'].replace('\n', '\\n'))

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
print('TARGETED1_DIAG_ROWS', len(diag))

def evaluate_targeted(epoch):
    model.eval()
    f_outs = {t.id: cr2.generate_greedy(model, t.prompt, 160)
              for t in ev.FOUNDATION_TASKS}
    f_pass, _ = ev.run_suite(ev.FOUNDATION_TASKS, f_outs,
                             label=f'TARGETED1_EPOCH{epoch}_FOUNDATION')
    d_outs = {r['id']: cr2.generate_greedy(
        model, r['prompt'], min(220, len(r['target'].encode()) + 30)) for r in diag}
    d_pass, _ = ev.run_suite(diag_tasks, d_outs,
                             label=f'TARGETED1_EPOCH{epoch}_DIAG27')
    t_loss, t_acc, sig_acc = teacher(val120)
    print('TARGETED1_EPOCH_SUMMARY', epoch, 'foundation', f_pass, '/6',
          'diag27', d_pass, '/27', 'teacher_loss', t_loss,
          'target_acc', t_acc, 'signature_acc', sig_acc, flush=True)
    return f_pass, d_pass, t_acc, sig_acc

EPOCHS, PEAK_LR = 2, 2.5e-6
steps_per_epoch = math.ceil(len(targeted) / 7)
total_steps = EPOCHS * steps_per_epoch
print('TARGETED1_PLAN epochs', EPOCHS, 'steps', total_steps, 'peak_lr', PEAK_LR)
opt = torch.optim.AdamW(model.parameters(), lr=PEAK_LR,
                        betas=(0.9, 0.95), weight_decay=0.0)
scaler = torch.amp.GradScaler('cuda')
best_score, best_epoch, best_state = None, None, None
global_step = 0

for epoch in range(1, EPOCHS + 1):
    model.train()
    epoch_rng = random.Random(20270110 + epoch)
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
        if global_step % 8 == 0 or global_step == total_steps:
            print('TARGETED1_STEP', global_step, '/', total_steps,
                  'loss_recent', round(sum(losses[-8:]) / len(losses[-8:]), 4),
                  'lr', lr, flush=True)

    f_pass, d_pass, t_acc, sig_acc = evaluate_targeted(epoch)
    if f_pass == 6:
        score = (d_pass, sig_acc, t_acc)
        if best_score is None or score > best_score:
            best_score, best_epoch = score, epoch
            best_state = {k: v.detach().cpu().clone()
                          for k, v in model.state_dict().items()}
            print('TARGETED1_NEW_BEST epoch', epoch, 'score', score, flush=True)
    if f_pass == 6 and d_pass >= 8:
        print('TARGETED1_EARLY_STOP_GOOD')
        break
    if f_pass <= 3:
        print('TARGETED1_EARLY_STOP_FOUNDATION_BROKEN')
        break

if best_state is not None:
    model.load_state_dict(best_state)
    model.eval()
    out_path = root + '/ZYRQUEN_CANDIDATE_CR4_TARGETED1_BEST_UNVERIFIED.pt'
    torch.save({'config': config, 'base_epoch': ckpt.get('epoch'),
                'model_state_dict': best_state,
                'targeted1_best_epoch': best_epoch,
                'targeted1_score': best_score}, out_path)
    print('TARGETED1_SAVED', out_path)
    print('TARGETED1_SAVED_SIZE', os.path.getsize(out_path))
    print('TARGETED1_SAVED_SHA256', cr2.sha256_file(out_path))
else:
    model.load_state_dict(base_state)
    model.eval()
    print('TARGETED1_NO_CANDIDATE_SAVED_CR4_RESTORED')
print('TARGETED1_DONE_MAIN_NOT_OVERWRITTEN')

<?php
// templates/custody_table.php - expects $custody = ['chain' => ..., 'entries' => [...]].
?>
<?= tableStart([['#', 3], ['Time (MYT / UTC)', 11.5], ['Action', 13], ['Who', 10.5], ['Item hash', 11],
    ['Entry hash (prev → this)', 14]], 'text-xs font-mono') ?>
    <?php foreach ($custody['entries'] as $c): ?>
    <tr>
        <td><?= (int)$c['seq'] ?></td>
        <td><?= e(showTimeBoth($c['at'])) ?></td>
        <td><?= e($c['action']) ?><?= $c['evidence_id'] ? ' <span class="text-indigo-400">' . e($c['evidence_id']) . '</span>' : '' ?><br><span class="text-slate-500"><?= e($c['detail'] ?? '') ?></span></td>
        <td><?= e($c['by']) ?></td>
        <td><?= e($c['item_hash'] ?: '—') ?></td>
        <td class="text-slate-500"><?= e(substr($c['prev_hash'] ?: '(start)', 0, 16)) ?>… →<br><span class="text-slate-300"><?= e($c['entry_hash']) ?></span></td>
    </tr>
    <?php endforeach; ?>
<?= tableEnd() ?>

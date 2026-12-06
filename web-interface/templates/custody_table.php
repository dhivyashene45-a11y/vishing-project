<?php
// templates/custody_table.php - expects $custody = ['chain' => ..., 'entries' => [...]].
?>
<table class="w-full text-left text-xs font-mono">
    <tr class="text-slate-400"><th class="py-2">#</th><th>Time (MYT / UTC)</th><th>Action</th><th>Who</th><th>Item hash</th><th>Entry hash (prev → this)</th></tr>
    <?php foreach ($custody['entries'] as $c): ?>
    <tr class="border-t border-slate-800/60 align-top">
        <td class="py-2"><?= (int)$c['seq'] ?></td>
        <td class="whitespace-nowrap pr-2"><?= e(showTimeBoth($c['at'])) ?></td>
        <td class="pr-2"><?= e($c['action']) ?><?= $c['evidence_id'] ? ' <span class="text-indigo-400">' . e($c['evidence_id']) . '</span>' : '' ?><br><span class="text-slate-500"><?= e($c['detail'] ?? '') ?></span></td>
        <td class="pr-2"><?= e($c['by']) ?></td>
        <td class="break-all max-w-[12rem] pr-2"><?= e($c['item_hash'] ?: '—') ?></td>
        <td class="break-all max-w-[14rem] text-slate-500"><?= e(substr($c['prev_hash'] ?: '(start)', 0, 16)) ?>… →<br><span class="text-slate-300"><?= e($c['entry_hash']) ?></span></td>
    </tr>
    <?php endforeach; ?>
</table>

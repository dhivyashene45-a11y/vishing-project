<?php
// templates/layout.php - shared page frame and small UI pieces for the investigator pages.

function pageStart(string $title, string $subtitle = '', string $actions = ''): void {
    global $page_title;
    $page_title = $title . ' - Vishing Shield';
    include __DIR__ . '/header.php';
    echo '<div class="flex">';
    include __DIR__ . '/sidebar.php';
    echo '<main class="ml-64 flex-1 min-w-0 min-h-screen">'
        . '<header class="bg-[#0d111c]/80 backdrop-blur px-6 py-4 border-b border-slate-800/80 sticky top-0 z-10 flex items-center justify-between gap-4">'
        . '<div><h2 class="text-xl font-bold text-slate-100">' . e($title) . '</h2>'
        . ($subtitle !== '' ? '<p class="text-xs text-slate-400 font-mono">' . e($subtitle) . '</p>' : '')
        . '</div><div class="flex gap-2">' . $actions . '</div></header>'
        . backendNotice() . flashNotice()
        . '<div class="p-6 space-y-5 max-w-7xl" data-live-content>';
}

function pageEnd(): void {
    echo '</div></main></div><script src="live.js"></script><script src="alert_toast.js"></script>';
    include __DIR__ . '/footer.php';
}

/** One message after a redirect (Post/Redirect/Get). */
function flash(string $text, string $type = 'success'): void {
    $_SESSION['flash'] = [$text, $type];
}

function flashNotice(): string {
    if (empty($_SESSION['flash'])) return '';
    [$text, $type] = $_SESSION['flash'];
    unset($_SESSION['flash']);
    $cls = $type === 'success' ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                                : 'bg-amber-500/10 border-amber-500/30 text-amber-400';
    return '<div data-live-keep class="mx-6 mt-6 p-4 rounded-xl border ' . $cls . '">' . e($text) . '</div>';
}

function card(string $inner, string $title = '', string $extra = ''): string {
    return '<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 ' . $extra . '">'
        . ($title !== '' ? '<h3 class="text-sm font-bold text-slate-200 mb-3">' . e($title) . '</h3>' : '')
        . $inner . '</section>';
}

/** Label / value rows. Values are escaped unless the key ends with '!'. */
function kvRows(array $rows): string {
    $out = '';
    foreach ($rows as $k => $v) {
        $raw = str_ends_with($k, '!');
        $label = $raw ? substr($k, 0, -1) : $k;
        $out .= '<div class="flex justify-between gap-6 py-2 border-b border-slate-800/40 text-sm">'
            . '<span class="text-slate-400 shrink-0">' . e($label) . '</span>'
            . '<span class="font-mono text-slate-200 text-right break-all">' . ($raw ? $v : e($v ?? '—')) . '</span></div>';
    }
    return $out;
}

function button(string $label, string $icon = '', string $kind = 'primary'): string {
    $cls = [
        'primary' => 'bg-indigo-600 hover:bg-indigo-500 text-white',
        'ghost'   => 'bg-slate-800/60 hover:bg-slate-700 text-slate-200 border border-slate-700',
        'warn'    => 'bg-amber-500/10 hover:bg-amber-500/20 text-amber-300 border border-amber-500/30',
    ][$kind];
    return '<button type="submit" class="px-3 py-2 rounded-lg text-xs font-semibold ' . $cls . '">'
        . ($icon ? '<i class="fa-solid ' . $icon . ' mr-1"></i>' : '') . e($label) . '</button>';
}

function linkButton(string $href, string $label, string $icon = '', string $kind = 'ghost'): string {
    $cls = $kind === 'primary' ? 'bg-indigo-600 hover:bg-indigo-500 text-white'
                               : 'bg-slate-800/60 hover:bg-slate-700 text-slate-200 border border-slate-700';
    return '<a href="' . e($href) . '" class="px-3 py-2 rounded-lg text-xs font-semibold ' . $cls . '">'
        . ($icon ? '<i class="fa-solid ' . $icon . ' mr-1"></i>' : '') . e($label) . '</a>';
}

function badge(string $text): string {
    $t = strtolower($text);
    $cls = str_contains($t, 'ai likely') || $t === 'spoof' || $t === 'modified' || str_contains($t, 'broken') || str_contains($t, 'altered')
        ? 'bg-red-500/10 text-red-400 border-red-500/30'
        : (str_contains($t, 'human') || $t === 'authentic' || $t === 'match' || $t === 'intact' || $t === 'open' || $t === 'accepted' || $t === 'granted'
            ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
            : 'bg-slate-500/10 text-slate-300 border-slate-500/30');
    return '<span class="px-2 py-0.5 rounded-full border text-[11px] font-mono ' . $cls . '">' . e($text) . '</span>';
}

/**
 * Start of a data table: header row and fixed column widths. $cols = [[label, width in rem], ...].
 * The widths add up to the table's min-width, so on a narrow screen it scrolls sideways instead of
 * squashing the columns. Close with tableEnd(). Styles: .vs-table in templates/header.php.
 */
function tableStart(array $cols, string $class = 'text-xs'): string {
    $colgroup = $head = '';
    $min = 0;
    foreach ($cols as [$label, $rem]) {
        $colgroup .= '<col style="width:' . $rem . 'rem">';
        $head .= '<th scope="col">' . e($label) . '</th>';
        $min += $rem;
    }
    return '<div class="vs-scroll"><table class="vs-table ' . e($class) . '" style="min-width:' . $min . 'rem">'
        . '<colgroup>' . $colgroup . '</colgroup><thead><tr>' . $head . '</tr></thead><tbody>';
}

/** A full-width message row ("No blocked numbers.") inside a tableStart() table. */
function tableEmpty(int $cols, string $text): string {
    return '<tr><td colspan="' . $cols . '" class="text-slate-500">' . e($text) . '</td></tr>';
}

function tableEnd(): string {
    return '</tbody></table></div>';
}

/** Hidden fields for a POST form: CSRF token + action. */
function formStart(string $action, string $what, array $hidden = [], string $class = 'inline'): string {
    $h = csrfField() . '<input type="hidden" name="do" value="' . e($what) . '">';
    foreach ($hidden as $k => $v) $h .= '<input type="hidden" name="' . e($k) . '" value="' . e($v) . '">';
    return '<form method="POST" action="' . e($action) . '" class="' . e($class) . '">' . $h;
}

/**
 * "Block number" form for the call and case pages. Posts to blocklist.php, which records it in the
 * audit trail and (with a case) in the case's chain of custody, then comes back to this page.
 */
function blockNumberForm(array $numbers, array $caseIds, string $backPage, string $backId): string {
    $numbers = array_values(array_unique(array_filter($numbers, fn($n) => is_string($n) && preg_match('/\d{3,}/', $n))));
    if (!$numbers) return '';
    $input = 'bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200';
    $numberField = count($numbers) === 1
        ? '<input type="hidden" name="number" value="' . e($numbers[0]) . '"><span class="font-mono text-sm text-slate-200">' . e($numbers[0]) . '</span>'
        : '<select name="number" class="' . $input . '">' . implode('', array_map(fn($n) => '<option>' . e($n) . '</option>', $numbers)) . '</select>';
    $caseField = '<select name="case_id" class="' . $input . '"><option value="">No case</option>'
        . implode('', array_map(fn($c) => '<option ' . ($c === $backId ? 'selected' : '') . '>' . e($c) . '</option>', array_unique($caseIds)))
        . '</select>';
    return formStart('blocklist.php', 'block', ['back_page' => $backPage, 'back_id' => $backId], 'flex flex-wrap gap-2 items-center')
        . $numberField
        . '<input name="reason" required minlength="3" maxlength="200" placeholder="Reason (required)" class="' . $input . ' w-64">'
        . $caseField
        . '<input type="date" name="review_date" min="' . date('Y-m-d') . '" title="Review date (optional)" class="' . $input . '">'
        . button('Block number', 'fa-ban', 'warn') . '</form>'
        . '<p class="text-xs text-slate-500 mt-2">Blocked numbers are rejected on app users&#39; phones before they ring. '
        . 'See <a class="text-indigo-400 hover:underline" href="blocklist.php">Blocklist</a>.</p>';
}


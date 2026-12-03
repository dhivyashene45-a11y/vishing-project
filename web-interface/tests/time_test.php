<?php
// Run:  php web-interface/tests/time_test.php
// The zone is changed during the test to prove that php.ini has no effect.
require __DIR__ . '/../time.php';

$cases = [
    // the reported bug: sharing turned on at 02:42 MYT
    ['2026-12-03T18:42:08.000000Z',      '2026-12-04 02:42:08 MYT (UTC+08:00)'],
    ['2026-12-03T18:42:08+00:00',        '2026-12-04 02:42:08 MYT (UTC+08:00)'],
    ['2026-12-03T19:42:08+01:00',        '2026-12-04 02:42:08 MYT (UTC+08:00)'],
    ['2026-12-03 18:42:08',              '2026-12-04 02:42:08 MYT (UTC+08:00)'],
    ['2026-07-01T00:00:00Z',             '2026-07-01 08:00:00 MYT (UTC+08:00)'],   // summer: no change
    ['2026-12-31T16:00:00Z',             '2027-01-01 00:00:00 MYT (UTC+08:00)'],   // new year
    ['2028-02-28T16:30:00Z',             '2028-02-29 00:30:00 MYT (UTC+08:00)'],   // leap day
    [null, '—'], ['', '—'], ['not a time', '—'],
];
$fail = 0;
$check = function ($got, $want, $what) use (&$fail) {
    if ($got !== $want) {
        $fail++;
        echo "FAIL $what: got '$got', want '$want'\n";
    }
};
foreach (['Europe/Berlin', 'America/New_York', 'UTC', 'Asia/Kuala_Lumpur'] as $zone) {
    date_default_timezone_set($zone);
    foreach ($cases as [$in, $want]) {
        $check(showTime($in), $want, "$zone showTime(" . var_export($in, true) . ')');
    }
    $check(showUnixTime(strtotime('2026-12-03T18:42:08Z')), '2026-12-04 02:42:08 MYT (UTC+08:00)', "$zone showUnixTime");
    $check(substr(utcNow(), -1), 'Z', "$zone utcNow");
    $check(abs(strtotime(utcNow()) - time()) <= 1, true, "$zone utcNow value");
}
echo $fail ? "$fail failed\n" : "All time tests passed\n";
exit($fail ? 1 : 0);

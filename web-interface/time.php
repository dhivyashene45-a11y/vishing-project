<?php
// Time rule: stored and hashed in UTC, shown in Malaysia time with a label.
// The zone is set here on purpose, so php.ini does not matter.

const DISPLAY_ZONE = 'Asia/Kuala_Lumpur';

function formatMyt(DateTimeInterface $t): string {
    return DateTimeImmutable::createFromInterface($t)
        ->setTimezone(new DateTimeZone(DISPLAY_ZONE))
        ->format('Y-m-d H:i:s') . ' MYT (UTC+08:00)';
}

/** Shows a stored time. A value without a zone is UTC. */
function showTime(?string $stored): string {
    if ($stored === null || trim($stored) === '') return '—';
    try {
        return formatMyt(new DateTimeImmutable($stored, new DateTimeZone('UTC')));
    } catch (Exception $e) {
        return '—';
    }
}

function showUnixTime(int $seconds): string {
    return formatMyt(new DateTimeImmutable('@' . $seconds));
}

/** The time now, in UTC, for files that machines read. */
function utcNow(): string {
    return gmdate('Y-m-d\TH:i:s\Z');
}


/** Malaysia time with the UTC time next to it, e.g. "2026-12-07 14:00:05 MYT (06:00:05 UTC)". */
function showTimeBoth(?string $stored): string {
    if ($stored === null || trim($stored) === '') return '—';
    try {
        $t = new DateTimeImmutable($stored, new DateTimeZone('UTC'));
    } catch (Exception $e) {
        return '—';
    }
    $myt = $t->setTimezone(new DateTimeZone(DISPLAY_ZONE));
    $utc = $t->setTimezone(new DateTimeZone('UTC'));
    $sameDay = $myt->format('Y-m-d') === $utc->format('Y-m-d');
    return $myt->format('Y-m-d H:i:s') . ' MYT (' . $utc->format($sameDay ? 'H:i:s' : 'Y-m-d H:i:s') . ' UTC)';
}

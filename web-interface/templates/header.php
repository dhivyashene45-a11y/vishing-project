<?php// templates/header.php
?>
<!DOCTYPE html>
<html lang="en" class="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title><?php echo $page_title ?? 'Vishing Shield'; ?></title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: 'Inter', sans-serif; background: #0a0d14; color: #f1f5f9; }
        .font-sans { font-family: 'Inter', sans-serif; }
        .font-mono { font-family: 'JetBrains Mono', monospace; }
        ::-webkit-scrollbar { width: 6px; }
        ::-webkit-scrollbar-track { background: #0d111c; }
        ::-webkit-scrollbar-thumb { background: #1e293b; border-radius: 3px; }
        .card-hover { transition: all 0.3s ease; }
        .card-hover:hover { transform: translateY(-2px); box-shadow: 0 20px 40px rgba(0,0,0,0.3); }
        .badge-synthetic { background: rgba(239, 68, 68, 0.1); color: #ef4444; border: 1px solid rgba(239, 68, 68, 0.3); }
        .badge-human { background: rgba(16, 185, 129, 0.1); color: #10b981; border: 1px solid rgba(16, 185, 129, 0.3); }
        /* Data tables (tableStart() in layout.php): fixed column widths from a <colgroup>, so headers and
           cells line up; every cell vertically centred; narrow screens scroll sideways (min-width). */
        .vs-scroll { overflow-x: auto; max-width: 100%; }
        .vs-table { width: 100%; table-layout: fixed; border-collapse: collapse; text-align: left; }
        .vs-table th, .vs-table td { vertical-align: middle; padding: 0.5rem 0.75rem 0.5rem 0; overflow-wrap: anywhere; }
        .vs-table th:last-child, .vs-table td:last-child { padding-right: 0; }
        .vs-table th { color: #94a3b8; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .vs-table td { height: 3.25rem; }
        .vs-table tbody tr { border-top: 1px solid rgba(30, 41, 59, 0.6); }
        .vs-table.vs-padded th, .vs-table.vs-padded td { padding: 0.875rem 1.5rem; }
        .vs-table .vs-nowrap { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; overflow-wrap: normal; }
    </style>
</head>
<body>
param([switch]$PrepareOnly, [string]$BotUsername = 'PRkit_coin_app')

$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1')
Set-Location (Split-Path $PSScriptRoot -Parent)
function Run([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed ($LASTEXITCODE)." }
}
$python = (Resolve-Path '.venv/Scripts/python.exe').Path
$state = Join-Path $env:LOCALAPPDATA 'PRCoins-TelegramReview'
$data = Join-Path $state 'pgdata'
New-Item -ItemType Directory -Path $state -Force | Out-Null
if (!$PrepareOnly) {
    Add-Type -AssemblyName PresentationFramework
    $dialog = New-Object System.Windows.Window
    $dialog.Title = 'PR Coins - Telegram test'
    $dialog.SizeToContent = 'WidthAndHeight'
    $dialog.WindowStartupLocation = 'CenterScreen'
    $dialog.Topmost = $true
    $panel = New-Object System.Windows.Controls.StackPanel
    $panel.Margin = 20
    $label = New-Object System.Windows.Controls.TextBlock
    $label.Text = "BotFather token for @$BotUsername"
    $inputBox = New-Object System.Windows.Controls.PasswordBox
    $inputBox.Width = 360
    $inputBox.Margin = '0,10,0,10'
    $ok = New-Object System.Windows.Controls.Button
    $ok.Content = 'Start test'
    $ok.IsDefault = $true
    $ok.Add_Click({ if ($inputBox.SecurePassword.Length) { $dialog.DialogResult = $true } })
    foreach ($control in @($label,$inputBox,$ok)) { [void]$panel.Children.Add($control) }
    $dialog.Content = $panel
    $dialog.Add_ContentRendered({
        [void]$dialog.Activate()
        [void]$inputBox.Focus()
        if ($env:PRCOINS_WINDOW_READY) { [IO.File]::WriteAllText($env:PRCOINS_WINDOW_READY, 'ready') }
    })
    if ($dialog.ShowDialog() -ne $true) { return }
    $token = $inputBox.SecurePassword
    $inputBox.Clear()
}
function LocalPassword([string]$Name) {
    $file = Join-Path $state "$Name.dpapi"
    if (!(Test-Path $file)) {
        $password = ([guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N'))
        ConvertTo-SecureString $password -AsPlainText -Force | ConvertFrom-SecureString | Set-Content $file
    }
    $secure = Get-Content $file | ConvertTo-SecureString
    return [Net.NetworkCredential]::new('', $secure).Password
}
$env:PGPASSWORD = LocalPassword 'owner'
$runtime = LocalPassword 'runtime'
$botPassword = LocalPassword 'bot'
$env:PGUSER = 'review_owner'
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '55479'
$env:PGDATABASE = 'postgres'
$env:PGCLIENTENCODING = 'UTF8'
if (!(Test-Path (Join-Path $data 'PG_VERSION'))) {
    $pwfile = Join-Path $state ([guid]::NewGuid().ToString('N') + '.tmp')
    try {
        [IO.File]::WriteAllText($pwfile, $env:PGPASSWORD)
        Run initdb @('-D',$data,'-U','review_owner',"--pwfile=$pwfile",'-A','scram-sha-256','--encoding=UTF8','--locale=C')
    } finally {
        if (Test-Path $pwfile) { Remove-Item -LiteralPath $pwfile }
    }
}
& pg_ctl -D $data status *> $null
$started = $LASTEXITCODE -ne 0
try {
    if ($started) { Run pg_ctl @('-D',$data,'-l',(Join-Path $state 'postgres.log'),'-o','-h 127.0.0.1 -p 55479','-w','start') }
    $exists = & psql -XAt -c "SELECT count(*) FROM pg_roles WHERE rolname='review_app'"
    if ($LASTEXITCODE -ne 0) { throw 'Database connection failed.' }
    if ($exists -eq '0') {
        "CREATE ROLE review_app LOGIN PASSWORD '$runtime'" | & psql -X -v ON_ERROR_STOP=1
        if ($LASTEXITCODE -ne 0) { throw 'Runtime role initialization failed.' }
    }
    $env:DATABASE_URL = "postgresql+asyncpg://review_owner:$($env:PGPASSWORD)@127.0.0.1:55479/postgres"
    Run $python @('-m','alembic','upgrade','head')
    Run psql @('-X','-v','runtime_role=review_app','-f','packages/db/runtime_grants.sql')
    "SELECT 'CREATE ROLE review_bot LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='review_bot') \gexec
ALTER ROLE review_bot PASSWORD '$botPassword';" | & psql -X -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw 'Bot role initialization failed.' }
    Run psql @('-X','-v','bot_role=review_bot','-f','packages/db/bot_grants.sql')
    $env:DATABASE_URL = "postgresql+asyncpg://review_app:${runtime}@127.0.0.1:55479/postgres"
    $env:PRCOINS_BOT_DATABASE_URL = "postgresql+asyncpg://review_bot:${botPassword}@127.0.0.1:55479/postgres"
    Remove-Item Env:PGPASSWORD
    $env:VITE_BOT_USERNAME = $BotUsername
    Run npm.cmd @('--prefix','apps/web','run','build','--','--outDir','dist-telegram')
    if ($PrepareOnly) { Run $python @('-c','import asyncio; from scripts.telegram_review import review_data, cloudflared; cloudflared(); asyncio.run(review_data())') } else {
        $env:PRCOINS_REVIEW_TOKEN = [Net.NetworkCredential]::new('', $token).Password
        try { Run $python @('-m','scripts.telegram_review') } finally { Remove-Item Env:PRCOINS_REVIEW_TOKEN }
    }
} finally {
    if ($started -and (Test-Path (Join-Path $data 'postmaster.pid'))) { & pg_ctl -D $data -w stop }
    Remove-Item Env:PRCOINS_BOT_DATABASE_URL -ErrorAction SilentlyContinue
}

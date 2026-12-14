# Copia a esta PC (OneDrive) los respaldos más recientes que backup.sh deja en el VPS.
# Así hay una copia fuera del servidor si el VPS se pierde (como el 15/nov).
#
# Entra con el usuario "respaldo" (alias "vps-respaldo" en ~/.ssh/config, llave id_ed25519_vps_respaldo).
# Ese usuario NO es root: su llave tiene un comando forzado (/usr/local/bin/respaldo-mesa) que solo
# acepta "list", "sha ARCHIVO" y "get ARCHIVO"; sin shell, sin túneles, sin contraseña.
# Se corre desde el Programador de tareas de Windows cada 2 días a las 10:30, tarea
# "RESPALDO_MESA_AYUDA_VPS" (si la PC estaba apagada, corre al encenderla). Conserva 30 días.

# 'Continue': ssh escribe el banner del VPS en stderr y en PowerShell 5.1 eso no debe ser un error.
$ErrorActionPreference = 'Continue'
# Se usa el ssh de Git: el de Windows (System32\OpenSSH) rechaza llaves que otra cuenta local puede leer
# y ESET lo ha bloqueado antes ("Connection timed out").
$Ssh      = 'C:\Program Files\Git\usr\bin\ssh.exe'
$Host_    = 'vps-respaldo'
$Dest     = Join-Path $PSScriptRoot '..\..\respaldos_vps'
$KeepDays = 30
$Log      = Join-Path $Dest 'pull_backups.log'

New-Item -ItemType Directory -Force $Dest | Out-Null
function Write-Log($msg) { "[{0:yyyy-MM-dd HH:mm:ss}] $msg" -f (Get-Date) | Tee-Object -FilePath $Log -Append }

try {
    # El respaldo más nuevo de cada tipo
    $files = @(& $Ssh -o BatchMode=yes $Host_ list 2>$null | Where-Object { $_ -match '^(mesa_db_|uploads_)' })
    if ($LASTEXITCODE -ne 0 -or $files.Count -ne 2) { throw "No se pudo listar los respaldos del VPS" }

    foreach ($name in $files) {
        $local = Join-Path $Dest $name
        if (Test-Path $local) { Write-Log "Ya estaba: $name"; continue }

        # Descarga binaria: cmd.exe redirige los bytes sin que PowerShell los convierta a texto.
        & cmd.exe /c "`"$Ssh`" -o BatchMode=yes $Host_ get $name > `"$local.tmp`" 2>nul"
        if ($LASTEXITCODE -ne 0) { Remove-Item "$local.tmp" -ErrorAction SilentlyContinue; throw "Falló la copia de $name" }

        $remoto = (& $Ssh -o BatchMode=yes $Host_ sha $name 2>$null | Select-Object -Last 1)
        $propio = (Get-FileHash "$local.tmp" -Algorithm SHA256).Hash.ToLower()
        if ($remoto -ne $propio) { Remove-Item "$local.tmp"; throw "La firma SHA-256 de $name no coincide con la del VPS" }

        Move-Item -Force "$local.tmp" $local
        Write-Log ("Copiado y verificado: {0} ({1:N1} MB)" -f $name, ((Get-Item $local).Length / 1MB))
    }

    Get-ChildItem $Dest -File | Where-Object {
        $_.Name -match '^(mesa_db_.*\.sql\.gz|uploads_.*\.tar\.gz)$' -and $_.LastWriteTime -lt (Get-Date).AddDays(-$KeepDays)
    } | ForEach-Object { Remove-Item $_.FullName; Write-Log "Borrado (viejo): $($_.Name)" }
}
catch {
    Write-Log "ERROR: $_"
    exit 1
}

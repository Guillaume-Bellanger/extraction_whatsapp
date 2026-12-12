# Arrete l'application de classement si elle tourne (appele par installer.bat).
# 1) demande polie : commande "quitter" sur le port local 47613 ;
#    l'application finit le fichier en cours puis se ferme ;
# 2) si elle ne repond pas (ancienne version), arret force apres 20 secondes.
$port = 47613

function Ecoute {
    try { (New-Object Net.Sockets.TcpClient('127.0.0.1', $port)).Close(); return $true }
    catch { return $false }
}

if (-not (Ecoute)) { exit 0 }
Write-Host "Fermeture de l'application en cours..."
try {
    $c = New-Object Net.Sockets.TcpClient('127.0.0.1', $port)
    $b = [Text.Encoding]::ASCII.GetBytes('quitter')
    $c.GetStream().Write($b, 0, $b.Length)
    $c.Close()
} catch { }

for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Seconds 1
    if (-not (Ecoute)) { Start-Sleep -Seconds 3; exit 0 }
}

Write-Host "L'application ne repond pas : arret force."
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*gestion_patients*' } |
    ForEach-Object { Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }
Start-Sleep -Seconds 3
if (Ecoute) { exit 1 }
exit 0

# Semana 16 · Coordinación entre nodos

Semana de trabajo autónomo. La guía completa está en la plataforma
(`Semana_16_Guia_Trabajo_Autonomo`). Este archivo solo explica qué hay en cada carpeta.

| Carpeta | Para qué |
|---|---|
| `demo/lamport.py` | Simulación de relojes de Lamport. Corre con `python3 lamport.py`, sin Docker |
| `demo/etcd/` | Opcional. Tres nodos etcd que eligen líder con Raft (ver `demo/LEEME.md`) |
| `laboratorio/` | Laboratorio N°7. Se copia a su repositorio como `semana16/` |

## Partida rápida del laboratorio

```bash
cp -r laboratorio ../MI_REPO/semana16     # o cópienla con el explorador de archivos
cd ../MI_REPO/semana16
# editen .env y cambien EQUIPO=equipo por el nombre de su equipo
docker compose up -d --build
docker compose exec cliente python ver.py
```

En PowerShell el atajo `c` se define así.

```powershell
function c { docker compose exec cliente @args }
```

En bash o zsh.

```bash
alias c='docker compose exec cliente'
```

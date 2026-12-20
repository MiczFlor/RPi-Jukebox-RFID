# Known Issues

## Legacy ZeroMQ installation

The Jukebox no longer uses ZeroMQ. Native clients use the HTTP RPC endpoint
(`/api/v1/rpc`) and the WebSocket event API (`/api/v1/events`) instead of the
former TCP ports `5555` and `5558`. The installer removes PyZMQ from the
Jukebox virtual environment, but deliberately does not uninstall system
packages and does not delete files under `/usr/local`.

An installation upgraded from an older release may still have the `libzmq5`
and `python3-zmq` packages or the project's custom libzmq archive under
`/usr/local`. Both are unused unless other software on the system needs them.
First check which library is installed:

```bash
ldconfig -p | grep libzmq
```

Only if the old archive is known to have been installed by Phoniebox, its
libzmq-specific files can be removed before refreshing the linker cache:

```bash
sudo rm -f /usr/local/lib/libzmq.so*
sudo rm -f /usr/local/lib/pkgconfig/libzmq.pc
sudo rm -f /usr/local/include/zmq.h /usr/local/include/zmq_utils.h
sudo rm -rf /usr/local/lib/cmake/ZeroMQ
sudo ldconfig
```

Do not remove unrelated files from `/usr/local`.

## Configuration

In `jukebox.yaml` (and all other config files):
Always use relative path from folder `src/jukebox` (`../../`), but do not use relative paths with `~/`.

**Sole** exception is in `playermpd.mpd_conf`.

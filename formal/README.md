# Formal checks

Tests run one ordering of events at a time. The relay's connection bugs came from
orderings nobody wrote down (a reconnect arriving while the old connection is still being
cleaned up), so that part is also described as a [TLA+](https://lamport.azurewebsites.net/tla/tla.html)
model and TLC tries every ordering.

## Run

```bash
scripts/check-formal.sh    # Java 11+; downloads tla2tools.jar (pinned by SHA-256) once
```

It first checks the current design, then a set of broken variants. Every property must
fail for at least one variant, otherwise it would prove nothing.

## `relay/RelayLifecycle.tla`

| Property | Meaning |
|----------|---------|
| `OnlyPeerOrTimeoutCloses` | The relay does not close a healthy connection unless a newer one takes over |
| `NewestIsRegistered` | The newest open connection is the one that receives commands |
| `RegisteredIsMonitored` | A registered connection has a running heartbeat |
| `NoTimerWhileConnected` | No grace period timer runs while the instance is connected |
| `DefaultExists` | While the instance is connected, there is a default instance |
| `ExplicitDefaultKept` | A default chosen with SET_DEFAULT is not undone by a reconnect |
| `DeadIsRemoved` | A Unity that stops answering PING is eventually unregistered |

Where each action lives in the code:

| Action | Code |
|--------|------|
| `RegisterBegin`, `RegisterEnd` | `InstanceRegistry.register`, start of `RelayServer._handle_unity_connection` |
| `HeartbeatFails` | `RelayServer._heartbeat_loop`, `_ping`, `_abort_connection` |
| `CleanupOwn` | `finally` of `_handle_unity_connection`, `InstanceRegistry.disconnect_with_grace_period` |
| `GraceExpires` | `InstanceRegistry._start_grace_period` |
| `SetDefaultOther` | `InstanceRegistry.set_default` |
| `OldCleanup*` | The code before the fix, kept to show that the check finds the original bugs |

## What a pass does not tell you

- The model is written by hand. TLC does not read the Python code, so a change to the
  functions above needs the same change in the model.
  `tests/test_relay_lifecycle.py` runs the orderings that broke against the real server.
- Up to 3 connections of one project are checked, plus one other project that can be made
  the default. The other project never disconnects.
- An action is the code between two `await`s. Adding an `await` inside one breaks this
  assumption: split the action too.
- Not covered: message contents, the command queue, `request_cache.py`, the reload status
  file, timing values, and the C# side.

## When TLC reports an error

The trace lists the actions in order. Reproduce it in `tests/test_relay_lifecycle.py`.
If the test fails, the relay has a bug. If it cannot be reproduced, compare the action with
the code it stands for, because the model is wrong.

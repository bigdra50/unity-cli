--------------------------- MODULE RelayLifecycle ---------------------------
(***************************************************************************)
(* Life cycle of ONE instance_id in the relay (relay/server.py and         *)
(* relay/instance_registry.py): register, takeover, drop, reload with      *)
(* grace period, heartbeat failure.                                        *)
(*                                                                         *)
(* One action = the code between two `await`s, because asyncio switches    *)
(* tasks only there. Fixed = FALSE keeps the behaviour of v3.12.0 so the   *)
(* check can be shown to catch the original bugs.                          *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS Conns,   \* TCP connections made by the same Unity project, in order
          Fixed,   \* TRUE = current code, FALSE = code before the fix
          Mutant   \* "none", or a mistake planted on purpose: shows that each
                   \* property can fail (scripts/check-formal.sh runs them all)

None == 0

VARIABLES
  pc,         \* handler of each connection
  open,       \* socket is open
  hung,       \* Unity stopped answering PING but TCP stays open
  reloading,  \* last STATUS was "reloading"
  hb,         \* the heartbeat task of the connection is running
  cur,        \* registry._instances[instance_id]
  lock,       \* holder of registry._lock
  target,     \* instance that a cleanup is working on (old code only)
  wasReload,  \* local variable of the cleanup (old code only)
  wasDef,     \* registry._was_default[instance_id]
  grace,      \* registry._grace_period_tasks has a running timer
  default,    \* "X" = this instance, "other" = chosen by SET_DEFAULT, "none"
  chosen      \* the last explicit SET_DEFAULT: "none" or "other"

vars == <<pc, open, hung, reloading, hb, cur, lock, target, wasReload,
          wasDef, grace, default, chosen>>

Init ==
  /\ pc = [c \in Conns |-> "new"]
  /\ open = [c \in Conns |-> FALSE]
  /\ hung = [c \in Conns |-> FALSE]
  /\ reloading = [c \in Conns |-> FALSE]
  /\ hb = [c \in Conns |-> FALSE]
  /\ cur = None /\ lock = None
  /\ target = [c \in Conns |-> None]
  /\ wasReload = [c \in Conns |-> FALSE]
  /\ wasDef = FALSE /\ grace = FALSE
  /\ default = "none" /\ chosen = "none"

----------------------------------------------------------------------------
(* InstanceRegistry.register *)

\* Lock taken, grace timer cancelled, an existing connection is closed (await).
RegisterBegin(c) ==
  /\ pc[c] = "new" /\ lock = None
  /\ \A d \in Conns : d < c => pc[d] # "new"
  /\ lock' = c
  /\ open' = [d \in Conns |-> IF d = c THEN TRUE
                              ELSE IF d = cur THEN FALSE ELSE open[d]]
  /\ grace' = (Mutant = "timer_survives" /\ grace)
  /\ default' = IF grace /\ wasDef THEN "X" ELSE default
  /\ wasDef' = IF grace THEN FALSE ELSE wasDef
  /\ pc' = [pc EXCEPT ![c] = "installing"]
  /\ UNCHANGED <<hung, reloading, hb, cur, target, wasReload, chosen>>

\* New instance stored, lock released, heartbeat task started.
RegisterEnd(c) ==
  /\ pc[c] = "installing"
  /\ cur' = c /\ lock' = None
  /\ default' = IF default = "none" /\ Mutant # "no_default" THEN "X" ELSE default
  /\ hb' = [hb EXCEPT ![c] = (Mutant # "no_heartbeat")]
  /\ pc' = [pc EXCEPT ![c] = "live"]
  /\ UNCHANGED <<open, hung, reloading, target, wasReload, wasDef, grace, chosen>>

----------------------------------------------------------------------------
(* Environment *)

Drop(c) ==
  /\ pc[c] = "live" /\ open[c]
  /\ open' = [open EXCEPT ![c] = FALSE]
  /\ UNCHANGED <<pc, hung, reloading, hb, cur, lock, target, wasReload,
                 wasDef, grace, default, chosen>>

Hang(c) ==
  /\ pc[c] = "live" /\ open[c] /\ ~hung[c]
  /\ hung' = [hung EXCEPT ![c] = TRUE]
  /\ UNCHANGED <<pc, open, reloading, hb, cur, lock, target, wasReload,
                 wasDef, grace, default, chosen>>

StatusReloading(c) ==
  /\ pc[c] = "live" /\ open[c] /\ ~reloading[c]
  /\ reloading' = [reloading EXCEPT ![c] = TRUE]
  /\ UNCHANGED <<pc, open, hung, hb, cur, lock, target, wasReload,
                 wasDef, grace, default, chosen>>

SetDefaultOther ==
  /\ chosen = "none"
  /\ chosen' = "other" /\ default' = "other"
  /\ wasDef' = IF Fixed THEN FALSE ELSE wasDef
  /\ UNCHANGED <<pc, open, hung, reloading, hb, cur, lock, target, wasReload, grace>>

----------------------------------------------------------------------------
(* RelayServer._heartbeat_loop: three PINGs without PONG *)

HeartbeatFails(c) ==
  /\ hb[c] /\ hung[c] /\ open[c]
  /\ hb' = [hb EXCEPT ![c] = FALSE]
  /\ open' = IF Fixed THEN [open EXCEPT ![c] = FALSE] ELSE open
  /\ UNCHANGED <<pc, hung, reloading, cur, lock, target, wasReload,
                 wasDef, grace, default, chosen>>

----------------------------------------------------------------------------
(* `finally` of _handle_unity_connection, and disconnect_with_grace_period *)

\* Effect of removing the instance from the registry
Release(reload, isDefault) ==
  /\ cur' = None
  /\ grace' = reload
  /\ wasDef' = (reload /\ isDefault)
  /\ default' = IF ~reload /\ default = "X" THEN "none" ELSE default

\* Old code: looks the instance up by id, then awaits close_connection().
OldCleanupBegin(c) ==
  /\ ~Fixed /\ pc[c] = "live" /\ ~open[c]
  /\ hb' = [d \in Conns |-> IF d = c \/ d = cur THEN FALSE ELSE hb[d]]
  /\ IF cur = None
     THEN /\ pc' = [pc EXCEPT ![c] = "done"]
          /\ UNCHANGED <<open, target, wasReload>>
     ELSE /\ target' = [target EXCEPT ![c] = cur]
          /\ wasReload' = [wasReload EXCEPT ![c] = reloading[cur]]
          /\ open' = [open EXCEPT ![cur] = FALSE]
          /\ pc' = [pc EXCEPT ![c] = "closing"]
  /\ UNCHANGED <<hung, reloading, cur, lock, wasDef, grace, default, chosen>>

\* Old code, after the await: deletes whatever is stored under the id now.
OldCleanupEnd(c) ==
  /\ pc[c] = "closing" /\ lock = None
  /\ open' = IF cur = None THEN open ELSE [open EXCEPT ![cur] = FALSE]
  /\ Release(wasReload[c], default = "X")
  /\ pc' = [pc EXCEPT ![c] = "done"]
  /\ UNCHANGED <<hung, reloading, hb, lock, target, wasReload, chosen>>

\* Current code: one step under the lock, only for the handler's own instance.
CleanupOwn(c) ==
  /\ Fixed /\ pc[c] = "live" /\ ~open[c] /\ lock = None
  /\ hb' = [hb EXCEPT ![c] = FALSE]
  /\ pc' = [pc EXCEPT ![c] = "done"]
  /\ IF cur = c \/ Mutant = "release_any"
                THEN Release(reloading[c], default = "X")
                ELSE UNCHANGED <<cur, grace, wasDef, default>>
  /\ UNCHANGED <<open, hung, reloading, lock, target, wasReload, chosen>>

GraceExpires ==
  /\ grace /\ lock = None
  /\ grace' = FALSE /\ wasDef' = FALSE
  /\ default' = IF wasDef /\ default = "X" THEN "none" ELSE default
  /\ UNCHANGED <<pc, open, hung, reloading, hb, cur, lock, target, wasReload, chosen>>

----------------------------------------------------------------------------
Server(c) == \/ RegisterEnd(c) \/ HeartbeatFails(c)
             \/ OldCleanupBegin(c) \/ OldCleanupEnd(c) \/ CleanupOwn(c)

Next == \/ \E c \in Conns : \/ RegisterBegin(c) \/ Server(c) \/ Drop(c)
                            \/ Hang(c) \/ StatusReloading(c)
        \/ SetDefaultOther \/ GraceExpires

Spec == Init /\ [][Next]_vars /\ \A c \in Conns : WF_vars(Server(c))

----------------------------------------------------------------------------
(* Properties *)

Newest(c) == \A d \in Conns : d > c => pc[d] = "new"

\* The server never closes the newest healthy connection by itself.
OnlyPeerOrTimeoutCloses ==
  [][\A c \in Conns :
       (pc[c] = "live" /\ open[c] /\ ~open'[c] /\ ~hung[c])
         => \/ \E d \in Conns : d > c /\ pc[d] = "new" /\ pc'[d] = "installing"
            \/ Drop(c)]_vars

\* The newest open connection is the one that receives commands...
NewestIsRegistered ==
  \A c \in Conns : (pc[c] = "live" /\ open[c] /\ Newest(c)) => cur = c

\* ...and it stays monitored.
RegisteredIsMonitored ==
  \A c \in Conns : (cur = c /\ open[c] /\ ~hung[c] /\ lock = None) => hb[c]

\* A grace timer must not run while the instance is connected.
NoTimerWhileConnected == grace => cur = None

\* A connected instance always leaves some default to talk to.
DefaultExists == (cur # None /\ lock = None) => default # "none"

\* An explicit SET_DEFAULT is not undone by a reconnect.
ExplicitDefaultKept == chosen = "other" => default = "other"

\* A Unity that stopped answering is eventually removed.
DeadIsRemoved == \A c \in Conns : hung[c] ~> cur # c
=============================================================================

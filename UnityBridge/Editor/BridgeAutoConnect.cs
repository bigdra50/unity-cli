using System;
using System.Net.Sockets;
using System.Threading.Tasks;
using UnityBridge.Helpers;
using UnityEditor;
using UnityEngine;

namespace UnityBridge
{
    /// <summary>
    /// Keeps the Editor connected without any click: joins a relay that is already
    /// listening, or starts one when the port is free.
    /// </summary>
    [InitializeOnLoad]
    internal static class BridgeAutoConnect
    {
        internal enum Step
        {
            Wait,
            Connect,
            StartServer
        }

        internal const int MaxServerStarts = 3;

        private const string SessionStateKeyPaused = "UnityBridge.AutoConnect.Paused";
        private const string SessionStateKeyServerStarts = "UnityBridge.AutoConnect.ServerStarts";

        // BridgeReloadHandler reconnects on the first update after a reload, so let it go first
        private const double InitialDelaySeconds = 1;
        private const double RetryIntervalSeconds = 2;
        private const double MaxRetryIntervalSeconds = 60;
        private const int ProbeTimeoutMs = 1000;

        private static double _nextAttemptAt;
        private static double _retryInterval = RetryIntervalSeconds;
        private static bool _attemptRunning;

        /// <summary>
        /// True after the user disconnected or stopped the server. Lasts until they
        /// connect again or restart the Editor.
        /// </summary>
        internal static bool Paused
        {
            get => SessionState.GetBool(SessionStateKeyPaused, false);
            private set => SessionState.SetBool(SessionStateKeyPaused, value);
        }

        // Kept across reloads so a relay that cannot start is not launched forever
        private static int ServerStarts
        {
            get => SessionState.GetInt(SessionStateKeyServerStarts, 0);
            set => SessionState.SetInt(SessionStateKeyServerStarts, value);
        }

        static BridgeAutoConnect()
        {
            // Batch mode covers CI builds and asset import workers
            if (Application.isBatchMode) return;

            _nextAttemptAt = EditorApplication.timeSinceStartup + InitialDelaySeconds;
            EditorApplication.update += OnUpdate;
            EditorApplication.quitting += () => EditorApplication.update -= OnUpdate;
        }

        internal static void Pause() => Paused = true;

        internal static void Resume()
        {
            Paused = false;
            ServerStarts = 0;
            ResetRetry();
        }

        private static void ResetRetry()
        {
            _retryInterval = RetryIntervalSeconds;
            _nextAttemptAt = EditorApplication.timeSinceStartup + _retryInterval;
        }

        /// <summary>
        /// What to do while disconnected.
        /// </summary>
        internal static Step Decide(bool portOpen, bool hostIsLocal, bool serverRunning, int serverStarts)
        {
            if (portOpen) return Step.Connect;
            if (!hostIsLocal || serverRunning || serverStarts >= MaxServerStarts) return Step.Wait;
            return Step.StartServer;
        }

        internal static bool IsLocalHost(string host)
            => host == "127.0.0.1" || string.Equals(host, "localhost", StringComparison.OrdinalIgnoreCase);

        private static void OnUpdate()
        {
            if (_attemptRunning || EditorApplication.timeSinceStartup < _nextAttemptAt) return;
            _nextAttemptAt = EditorApplication.timeSinceStartup + _retryInterval;

            if (!ConnectionSettings.AutoConnect || Paused || !IsIdle()) return;

            AttemptAsync();
        }

        private static bool IsIdle()
        {
            if (EditorApplication.isCompiling || EditorApplication.isUpdating) return false;

            var client = BridgeManager.Instance.Client;
            return client == null || client.Status == ConnectionStatus.Disconnected;
        }

        private static async void AttemptAsync()
        {
            _attemptRunning = true;
            try
            {
                var host = ConnectionSettings.Host;
                var port = ConnectionSettings.Port;
                var portOpen = await IsPortOpenAsync(host, port);

                // The user may have connected, disconnected or changed the setting during the probe
                if (!ConnectionSettings.AutoConnect || Paused || !IsIdle()) return;
                if (host != ConnectionSettings.Host || port != ConnectionSettings.Port) return;

                var launcher = RelayServerLauncher.Instance;
                switch (Decide(portOpen, IsLocalHost(host), launcher.IsRunning, ServerStarts))
                {
                    case Step.Connect:
                        await BridgeManager.Instance.ConnectAsync(host, port);
                        ServerStarts = 0;
                        ResetRetry();
                        EditorStateCache.SyncCurrentState();
                        break;

                    case Step.StartServer:
                        ServerStarts++;
                        // Whatever refused us is gone, so do not wait out the backoff for our own relay
                        ResetRetry();
                        // Never kill what holds the port: it may be a relay other Editors use
                        launcher.Start(port, killExisting: false);
                        break;
                }
            }
            catch (Exception ex)
            {
                // Something listens but does not register us, and each failure logs an error
                _retryInterval = Math.Min(_retryInterval * 2, MaxRetryIntervalSeconds);
                _nextAttemptAt = EditorApplication.timeSinceStartup + _retryInterval;
                BridgeLog.Verbose($"Auto connect failed, retrying: {ex.Message}");
            }
            finally
            {
                _attemptRunning = false;
            }
        }

        internal static async Task<bool> IsPortOpenAsync(string host, int port)
        {
            using var client = new TcpClient();
            try
            {
                var connect = client.ConnectAsync(host, port);
                if (await Task.WhenAny(connect, Task.Delay(ProbeTimeoutMs)) != connect)
                {
                    // Observe the failure that disposing the client causes
                    _ = connect.ContinueWith(t => t.Exception, TaskContinuationOptions.OnlyOnFaulted);
                    return false;
                }

                await connect;
                return true;
            }
            catch (Exception ex) when (ex is SocketException or ObjectDisposedException)
            {
                return false;
            }
        }
    }
}

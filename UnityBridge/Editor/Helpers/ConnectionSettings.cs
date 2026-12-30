using UnityEditor;
using UnityEngine;

namespace UnityBridge.Helpers
{
    /// <summary>
    /// Relay host, port and auto-connect choice saved in EditorPrefs, shared by the window and the toolbar.
    /// </summary>
    internal static class ConnectionSettings
    {
        internal const string DefaultHost = "127.0.0.1";
        internal const string HostKey = "UnityBridge.Connection.Host";
        internal const string PortKey = "UnityBridge.Connection.Port";

        internal const string AutoConnectKey = "UnityBridge.Connection.AutoConnect";

        internal static bool AutoConnect
        {
            get => EditorPrefs.GetBool(AutoConnectKey, true);
            set => EditorPrefs.SetBool(AutoConnectKey, value);
        }

        internal static string Host
        {
            get => EditorPrefs.GetString(HostKey, DefaultHost);
            set => EditorPrefs.SetString(HostKey, value);
        }

        internal static int Port
        {
            get => Mathf.Clamp(EditorPrefs.GetInt(PortKey, ProtocolConstants.DefaultPort), 1, 65535);
            set => EditorPrefs.SetInt(PortKey, value);
        }
    }
}

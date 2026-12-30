using UnityEditor;
using UnityEngine;

namespace UnityBridge.Helpers
{
    /// <summary>
    /// Relay host and port saved in EditorPrefs, shared by the window and the toolbar.
    /// </summary>
    internal static class ConnectionSettings
    {
        internal const string DefaultHost = "127.0.0.1";
        internal const string HostKey = "UnityBridge.Connection.Host";
        internal const string PortKey = "UnityBridge.Connection.Port";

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

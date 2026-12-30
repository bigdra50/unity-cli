using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine.SceneManagement;

namespace UnityBridge.Helpers
{
    internal static class SceneDirtyMarker
    {
        /// <summary>
        /// Marks the active scene as modified.
        /// Does nothing in Play Mode: MarkSceneDirty throws there, and the changes are discarded on exit anyway.
        /// </summary>
        internal static void MarkActiveScene()
        {
            if (EditorApplication.isPlaying) return;

            EditorSceneManager.MarkSceneDirty(SceneManager.GetActiveScene());
        }
    }
}

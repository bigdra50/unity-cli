using Newtonsoft.Json.Linq;
using UnityBridge.Helpers;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace UnityBridge.Tools
{
    /// <summary>
    /// Handler for scene commands.
    /// Provides scene information, hierarchy traversal, loading, and saving.
    /// </summary>
    [BridgeTool("scene")]
    public static class Scene
    {
        private const int DefaultPageSize = 50;
        private const int DefaultDepth = 1;

        public static JObject HandleCommand(JObject parameters)
        {
            var action = parameters["action"]?.Value<string>() ?? "";

            return action.ToLowerInvariant() switch
            {
                "active" => GetActiveScene(),
                "hierarchy" => GetHierarchy(parameters),
                "load" => LoadScene(parameters),
                "save" => SaveScene(parameters),
                _ => throw new ProtocolException(
                    ErrorCode.InvalidParams,
                    $"Unknown action: {action}. Valid actions: active, hierarchy, load, save")
            };
        }

        private static JObject GetActiveScene()
        {
            var scene = SceneManager.GetActiveScene();

            return new JObject
            {
                ["name"] = scene.name,
                ["path"] = scene.path,
                ["buildIndex"] = scene.buildIndex,
                ["isDirty"] = scene.isDirty,
                ["isLoaded"] = scene.isLoaded,
                ["rootCount"] = scene.rootCount
            };
        }

        private static JObject GetHierarchy(JObject parameters)
        {
            var depth = parameters["depth"]?.Value<int>() ?? DefaultDepth;
            var pageSize = parameters["page_size"]?.Value<int>() ?? DefaultPageSize;
            var cursor = parameters["cursor"]?.Value<int>() ?? 0;

            if (pageSize < 1)
            {
                throw new ProtocolException(
                    ErrorCode.InvalidParams,
                    $"page_size must be 1 or greater: {pageSize}");
            }

            var rootObjects = SceneManager.GetActiveScene().GetRootGameObjects();
            var items = new JArray();
            var nextCursor = HierarchyPager.Collect(
                rootObjects,
                obj => obj.transform.childCount,
                (obj, i) => obj.transform.GetChild(i).gameObject,
                depth,
                cursor,
                pageSize,
                (obj, itemDepth) => items.Add(ToHierarchyItem(obj, itemDepth)));

            return new JObject
            {
                ["items"] = items,
                ["hasMore"] = nextCursor != HierarchyPager.End,
                ["nextCursor"] = nextCursor,
                ["totalRootCount"] = rootObjects.Length
            };
        }

        private static JObject ToHierarchyItem(GameObject obj, int depth)
        {
            return new JObject
            {
                ["name"] = obj.name,
                ["instanceID"] = obj.GetInstanceID(),
                ["childCount"] = obj.transform.childCount,
                ["activeSelf"] = obj.activeSelf,
                ["tag"] = obj.tag,
                ["layer"] = obj.layer,
                ["depth"] = depth
            };
        }

        private static JObject LoadScene(JObject parameters)
        {
            var path = parameters["path"]?.Value<string>();
            var name = parameters["name"]?.Value<string>();
            var additive = parameters["additive"]?.Value<bool>() ?? false;

            if (string.IsNullOrEmpty(path) && string.IsNullOrEmpty(name))
            {
                throw new ProtocolException(
                    ErrorCode.InvalidParams,
                    "Either 'path' or 'name' parameter is required");
            }

            var mode = additive
                ? OpenSceneMode.Additive
                : OpenSceneMode.Single;

            UnityEngine.SceneManagement.Scene loadedScene;

            if (!string.IsNullOrEmpty(path))
            {
                if (!System.IO.File.Exists(path))
                {
                    throw new ProtocolException(
                        ErrorCode.InvalidParams,
                        $"Scene not found at path: {path}");
                }

                loadedScene = EditorSceneManager.OpenScene(path, mode);
            }
            else
            {
                var scenePath = FindSceneByName(name);
                if (string.IsNullOrEmpty(scenePath))
                {
                    throw new ProtocolException(
                        ErrorCode.InvalidParams,
                        $"Scene not found with name: {name}");
                }

                loadedScene = EditorSceneManager.OpenScene(scenePath, mode);
            }

            return new JObject
            {
                ["message"] = $"Scene loaded: {loadedScene.name}",
                ["name"] = loadedScene.name,
                ["path"] = loadedScene.path
            };
        }

        private static string FindSceneByName(string name)
        {
            var guids = AssetDatabase.FindAssets($"t:Scene {name}");

            foreach (var guid in guids)
            {
                var assetPath = AssetDatabase.GUIDToAssetPath(guid);
                var sceneName = System.IO.Path.GetFileNameWithoutExtension(assetPath);

                if (sceneName == name)
                {
                    return assetPath;
                }
            }

            return null;
        }

        private static JObject SaveScene(JObject parameters)
        {
            var path = parameters["path"]?.Value<string>();
            var scene = SceneManager.GetActiveScene();

            if (string.IsNullOrEmpty(path) && string.IsNullOrEmpty(scene.path))
            {
                throw new ProtocolException(
                    ErrorCode.InvalidParams,
                    "Scene has no path. Specify '--path' to save to a new location.");
            }

            var saved = !string.IsNullOrEmpty(path)
                ? EditorSceneManager.SaveScene(scene, path)
                : EditorSceneManager.SaveScene(scene);

            if (!saved)
            {
                throw new ProtocolException(
                    ErrorCode.InternalError,
                    "Failed to save scene");
            }

            return new JObject
            {
                ["message"] = $"Scene saved: {scene.name}",
                ["name"] = scene.name,
                ["path"] = scene.path
            };
        }
    }
}

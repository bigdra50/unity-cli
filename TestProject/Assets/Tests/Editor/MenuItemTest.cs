using System.Linq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using UnityBridge.Tools;
using UnityEditor;
using UnityEngine;

namespace UnityBridge
{
    [TestFixture]
    public class MenuItemTest
    {
        private const string Prefix = "Tools/UnityBridgeMenuItemTest/";

        private static class MenuEntries
        {
            [UnityEditor.MenuItem(Prefix + "A")]
            [UnityEditor.MenuItem(Prefix + "B")]
            private static void Double()
            {
            }

            [UnityEditor.MenuItem(Prefix + "C")]
            private static void Single()
            {
            }
        }

        [Test]
        public void List_MethodWithTwoMenuItems_ListsBothAndTheRest()
        {
            var result = Tools.MenuItem.HandleCommand(new JObject { ["action"] = "list", ["filter"] = Prefix });

            Assert.That(
                result["items"].Select(i => i["path"].Value<string>()),
                Is.EqualTo(new[] { Prefix + "A", Prefix + "B", Prefix + "C" }));
        }

        [Test]
        public void Context_SelectedGameObjectWithoutTheMethod_IsAnError()
        {
            var go = new GameObject("MenuItemTest");
            var previous = Selection.objects;
            try
            {
                Selection.objects = new Object[] { go };

                Assert.Throws<ProtocolException>(() => Tools.MenuItem.HandleCommand(
                    new JObject { ["action"] = "context", ["method"] = nameof(MenuItemTestAsset.Mark) }));
            }
            finally
            {
                Selection.objects = previous;
                Object.DestroyImmediate(go);
            }
        }

        [Test]
        public void Context_SelectedAsset_IsInvoked()
        {
            var asset = ScriptableObject.CreateInstance<MenuItemTestAsset>();
            var previous = Selection.objects;
            try
            {
                Selection.objects = new Object[] { asset };

                Tools.MenuItem.HandleCommand(
                    new JObject { ["action"] = "context", ["method"] = nameof(MenuItemTestAsset.Mark) });

                Assert.That(asset.Marked, Is.True);
            }
            finally
            {
                Selection.objects = previous;
                Object.DestroyImmediate(asset);
            }
        }
    }

    public class MenuItemTestAsset : ScriptableObject
    {
        public bool Marked { get; private set; }

        [ContextMenu("UnityBridge MenuItemTest Mark")]
        public void Mark() => Marked = true;
    }
}

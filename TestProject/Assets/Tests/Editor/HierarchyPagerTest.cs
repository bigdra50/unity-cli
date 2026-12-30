using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;

namespace UnityBridge.Helpers
{
    [TestFixture]
    public class HierarchyPagerTest
    {
        private const int MaxNodes = 6;

        private sealed class Node
        {
            public readonly List<Node> Children = new();
        }

        /// <summary>
        /// Exhaustive check: for every forest of up to 6 nodes, every depth and every page size,
        /// following the cursor returns every node within the depth exactly once and in order.
        /// </summary>
        [Test]
        public void FollowingCursor_ReturnsEveryNodeOnce_ForAllSmallForests()
        {
            for (var nodes = 0; nodes <= MaxNodes; nodes++)
            {
                foreach (var forest in Forests(nodes))
                {
                    for (var depth = 0; depth <= nodes; depth++)
                    {
                        var expected = Flatten(forest, depth, 0).ToList();
                        for (var pageSize = 1; pageSize <= nodes + 1; pageSize++)
                        {
                            Assert.That(ReadAllPages(forest, depth, pageSize), Is.EqualTo(expected),
                                $"nodes={nodes} depth={depth} pageSize={pageSize}");
                        }
                    }
                }
            }
        }

        private static List<(Node, int)> ReadAllPages(List<Node> forest, int depth, int pageSize)
        {
            var all = new List<(Node, int)>();
            var cursor = 0;
            while (cursor != HierarchyPager.End)
            {
                var before = all.Count;
                cursor = HierarchyPager.Collect(forest, n => n.Children.Count, (n, i) => n.Children[i],
                    depth, cursor, pageSize, (n, d) => all.Add((n, d)));

                var pageCount = all.Count - before;
                Assert.That(pageCount, Is.LessThanOrEqualTo(pageSize));
                if (cursor != HierarchyPager.End)
                    Assert.That(pageCount, Is.EqualTo(pageSize), "only the last page may be short");
            }

            return all;
        }

        private static IEnumerable<(Node, int)> Flatten(List<Node> forest, int maxDepth, int depth)
        {
            if (depth > maxDepth) yield break;
            foreach (var node in forest)
            {
                yield return (node, depth);
                foreach (var item in Flatten(node.Children, maxDepth, depth + 1))
                    yield return item;
            }
        }

        /// <summary>All ordered forests with exactly <paramref name="nodes"/> nodes.</summary>
        private static IEnumerable<List<Node>> Forests(int nodes)
        {
            if (nodes == 0)
            {
                yield return new List<Node>();
                yield break;
            }

            for (var inFirst = 0; inFirst < nodes; inFirst++)
            {
                foreach (var children in Forests(inFirst))
                foreach (var rest in Forests(nodes - 1 - inFirst))
                {
                    var first = new Node();
                    first.Children.AddRange(children);
                    var forest = new List<Node> { first };
                    forest.AddRange(rest);
                    yield return forest;
                }
            }
        }
    }
}

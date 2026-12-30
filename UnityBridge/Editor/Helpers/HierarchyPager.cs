using System;
using System.Collections.Generic;

namespace UnityBridge.Helpers
{
    /// <summary>
    /// Pages through a forest in depth-first pre-order.
    /// The cursor counts visited nodes, so a page can end in the middle of a subtree.
    /// It is only valid for the same maxDepth.
    /// </summary>
    internal static class HierarchyPager
    {
        internal const int End = -1;

        /// <returns>Cursor of the next page, or <see cref="End"/> when nothing is left.</returns>
        internal static int Collect<T>(
            IReadOnlyList<T> roots,
            Func<T, int> childCount,
            Func<T, int, T> getChild,
            int maxDepth,
            int cursor,
            int pageSize,
            Action<T, int> onItem)
        {
            var index = 0;
            var collected = 0;

            // Returns false once a node beyond the page is reached
            bool Visit(T node, int depth)
            {
                if (index >= cursor)
                {
                    if (collected == pageSize) return false;
                    onItem(node, depth);
                    collected++;
                }

                index++;
                if (depth >= maxDepth) return true;

                var count = childCount(node);
                for (var i = 0; i < count; i++)
                {
                    if (!Visit(getChild(node, i), depth + 1)) return false;
                }

                return true;
            }

            foreach (var root in roots)
            {
                if (!Visit(root, 0)) return index;
            }

            return End;
        }
    }
}

using System;
using System.Linq;
using System.Reflection;

namespace UnityBridge.Helpers
{
    /// <summary>
    /// Finds a Type by full name or short name across all loaded assemblies.
    /// Consolidates duplicate FindType implementations from Asset.cs and Component.cs.
    /// </summary>
    internal static class TypeResolver
    {
        /// <summary>
        /// Resolve a type by name. Tries in order:
        /// 1. Type.GetType (assembly-qualified or mscorlib/executing assembly)
        /// 2. Assembly.GetType for each loaded assembly (full name match)
        /// 3. Short name match (Type.Name)
        /// </summary>
        public static Type FindType(string typeName)
        {
            if (string.IsNullOrEmpty(typeName))
                return null;

            // Try Type.GetType first (handles assembly-qualified names)
            var type = Type.GetType(typeName);
            if (type != null) return type;

            var assemblies = AppDomain.CurrentDomain.GetAssemblies();

            // An exact full name in any assembly wins over a short name in an earlier one
            foreach (var assembly in assemblies)
            {
                type = assembly.GetType(typeName);
                if (type != null) return type;
            }

            foreach (var assembly in assemblies)
            {
                try
                {
                    type = assembly.GetTypes().FirstOrDefault(t => t.Name == typeName);
                    if (type != null) return type;
                }
                catch (ReflectionTypeLoadException ex)
                {
                    BridgeLog.Warn(
                        $"Failed to load types from assembly '{assembly.GetName().Name}': {ex.Message}");
                }
            }

            return null;
        }
    }
}

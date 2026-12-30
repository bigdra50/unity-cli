namespace UnityBridge.Helpers
{
    /// <summary>
    /// Decides whether a test run that reports nothing was abandoned, e.g. cancelled in the Test Runner window.
    /// Results only arrive when a test starts or ends, so a long test is silent too.
    /// </summary>
    internal static class TestRunStaleness
    {
        internal const int IdleTimeoutSeconds = 120;
        internal const int RunningTestTimeoutSeconds = 1800;

        /// <param name="inPlayModeRun">A PlayMode run whose Play Mode is still active.</param>
        internal static bool IsStale(double inactiveSeconds, bool testInProgress, bool inPlayModeRun)
        {
            if (inPlayModeRun) return false;

            return inactiveSeconds > (testInProgress ? RunningTestTimeoutSeconds : IdleTimeoutSeconds);
        }
    }
}

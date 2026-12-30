using NUnit.Framework;
using UnityBridge.Helpers;

namespace UnityBridge
{
    [TestFixture]
    public class TestRunStalenessTest
    {
        [TestCase(119, false, false, false)]
        [TestCase(121, false, false, true)]
        [TestCase(150, true, false, false, Description = "a single EditMode test may take longer than the idle limit")]
        [TestCase(1801, true, false, true, Description = "cancelled in the middle of a test")]
        [TestCase(5000, true, true, false, Description = "Play Mode is still active")]
        public void IsStale(double inactiveSeconds, bool testInProgress, bool inPlayModeRun, bool expected)
        {
            Assert.That(
                TestRunStaleness.IsStale(inactiveSeconds, testInProgress, inPlayModeRun),
                Is.EqualTo(expected));
        }
    }
}

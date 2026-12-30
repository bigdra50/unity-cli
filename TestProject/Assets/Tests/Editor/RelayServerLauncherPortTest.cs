using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using NUnit.Framework;

namespace UnityBridge
{
    [TestFixture]
    public class RelayServerLauncherPortTest
    {
        /// <summary>
        /// Start() kills the process returned here, so a mere client of the port
        /// (such as this Editor) must never be reported.
        /// </summary>
        [Test]
        public void GetProcessIdForPort_OnlyConnectedSocketsRemain_ReturnsNoProcess()
        {
            var listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            var port = ((IPEndPoint)listener.LocalEndpoint).Port;

            using var client = new TcpClient();
            TcpClient accepted;
            try
            {
                client.Connect(IPAddress.Loopback, port);
                accepted = listener.AcceptTcpClient();
                Assert.That(RelayServerLauncher.GetProcessIdForPort(port), Is.EqualTo(Process.GetCurrentProcess().Id));
            }
            finally
            {
                listener.Stop();
            }

            using var _ = accepted;
            Assert.That(RelayServerLauncher.GetProcessIdForPort(port), Is.EqualTo(-1));
        }

        [Test]
        public void FindDescendants_ReturnsWholeSubtreeOnly()
        {
            const string table = "  10     1\n  20    10\n  30    20\n  40     1\n  50    40\n";

            Assert.That(RelayServerLauncher.FindDescendants(table, 10), Is.EquivalentTo(new[] { 20, 30 }));
        }

        [TestCase("100", "100", true)]
        [TestCase("200", "100", false, TestName = "IsSameStart_ReusedPid_ReturnsFalse")]
        [TestCase("", "100", true, TestName = "IsSameStart_UnknownTime_ReturnsTrue")]
        public void IsSameStart_ReturnsExpected(string current, string saved, bool expected)
        {
            Assert.That(RelayServerLauncher.IsSameStart(current, saved), Is.EqualTo(expected));
        }
    }
}

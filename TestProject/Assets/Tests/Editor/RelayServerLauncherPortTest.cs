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
    }
}

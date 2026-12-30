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
            client.Connect(IPAddress.Loopback, port);
            using var accepted = listener.AcceptTcpClient();
            listener.Stop();

            Assert.That(RelayServerLauncher.GetProcessIdForPort(port), Is.EqualTo(-1));
        }
    }
}

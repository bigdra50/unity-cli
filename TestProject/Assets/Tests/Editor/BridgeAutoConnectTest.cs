using System.Net;
using System.Net.Sockets;
using System.Threading.Tasks;
using NUnit.Framework;

namespace UnityBridge
{
    [TestFixture]
    public class BridgeAutoConnectTest
    {
        [Test]
        public void Decide_PortOpen_ConnectsInsteadOfStartingServer()
        {
            Assert.That(BridgeAutoConnect.Decide(true, true, false, 0), Is.EqualTo(BridgeAutoConnect.Step.Connect));
        }

        [Test]
        public void Decide_PortClosedOnLocalHost_StartsServer()
        {
            Assert.That(BridgeAutoConnect.Decide(false, true, false, 0), Is.EqualTo(BridgeAutoConnect.Step.StartServer));
        }

        [TestCase(false, false, 0, TestName = "Decide_RemoteHost_Waits")]
        [TestCase(true, true, 0, TestName = "Decide_ServerStillStarting_Waits")]
        [TestCase(true, false, BridgeAutoConnect.MaxServerStarts, TestName = "Decide_ServerKeepsFailing_Waits")]
        public void Decide_PortClosed_Waits(bool hostIsLocal, bool serverRunning, int serverStarts)
        {
            Assert.That(
                BridgeAutoConnect.Decide(false, hostIsLocal, serverRunning, serverStarts),
                Is.EqualTo(BridgeAutoConnect.Step.Wait));
        }

        [TestCase("127.0.0.1", true)]
        [TestCase("LocalHost", true)]
        [TestCase("192.168.0.10", false)]
        public void IsLocalHost_ReturnsExpected(string host, bool expected)
        {
            Assert.That(BridgeAutoConnect.IsLocalHost(host), Is.EqualTo(expected));
        }

        [Test]
        public void IsPortOpenAsync_FollowsListener()
        {
            var listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            var port = ((IPEndPoint)listener.LocalEndpoint).Port;
            try
            {
                // Off the main thread: blocking on the result here would deadlock its continuations
                Assert.That(Task.Run(() => BridgeAutoConnect.IsPortOpenAsync("127.0.0.1", port)).Result, Is.True);
            }
            finally
            {
                listener.Stop();
            }

            Assert.That(Task.Run(() => BridgeAutoConnect.IsPortOpenAsync("127.0.0.1", port)).Result, Is.False);
        }
    }
}

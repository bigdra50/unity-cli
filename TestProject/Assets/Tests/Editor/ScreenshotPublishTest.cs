using System.IO;
using NUnit.Framework;
using UnityBridge.Tools;

namespace UnityBridge
{
    [TestFixture]
    public class ScreenshotPublishTest
    {
        private string _dir;
        private string _temp;
        private string _path;

        [SetUp]
        public void SetUp()
        {
            _dir = Path.Combine(Path.GetTempPath(), Path.GetRandomFileName());
            Directory.CreateDirectory(_dir);
            _temp = Path.Combine(_dir, "temp.png");
            _path = Path.Combine(_dir, "out.png");
            File.WriteAllText(_path, "old");
        }

        [TearDown]
        public void TearDown() => Directory.Delete(_dir, recursive: true);

        [Test]
        public void ExistingFile_IsReplacedOnlyAfterTheNewCaptureStoppedGrowing()
        {
            var length = 0L;
            Assert.That(Screenshot.TryPublishCapture(_temp, _path, ref length), Is.False, "not written yet");

            File.WriteAllText(_temp, "ne");
            Assert.That(Screenshot.TryPublishCapture(_temp, _path, ref length), Is.False, "first sight");

            File.WriteAllText(_temp, "new");
            Assert.That(Screenshot.TryPublishCapture(_temp, _path, ref length), Is.False, "still growing");
            Assert.That(File.ReadAllText(_path), Is.EqualTo("old"));

            Assert.That(Screenshot.TryPublishCapture(_temp, _path, ref length), Is.True);
            Assert.That(File.ReadAllText(_path), Is.EqualTo("new"));
            Assert.That(File.Exists(_temp), Is.False);
        }
    }
}

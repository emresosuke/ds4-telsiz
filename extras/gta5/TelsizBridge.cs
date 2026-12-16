// TelsizBridge.cs - ScriptHookVDotNet v3 script for ds4-telsiz "game" mode.
//
// EXPERIMENTAL. Never compiled or run in game by the authors. Story mode only:
// do NOT use in GTA Online (the script also refuses to send while a network
// session is active). Requires ScriptHookV built for your game version
// and ScriptHookVDotNet v3.
//
// Install: copy this file into "<GTA V>\scripts\". SHVDN compiles .cs files
// in that folder when the game starts. Then run:  python -m telsiz game --source CABLE --main <laptop>
//
// Every 100 ms it sends one UDP datagram to 127.0.0.1:47800:
//   {"phone":true,"scripted":false,"wanted":2}
// phone    = a mobile phone call is ongoing
// scripted = a scripted conversation (mission dialogue) is ongoing. This also
//            covers face-to-face mission dialogue, not only radio/phone talk.
// wanted   = the player's wanted level (informational)

using System;
using System.Net.Sockets;
using System.Text;
using GTA;
using GTA.Native;

public class TelsizBridge : Script
{
    private const string Host = "127.0.0.1";
    private const int Port = 47800;
    private readonly UdpClient _udp = new UdpClient();

    public TelsizBridge()
    {
        Interval = 100;
        Tick += OnTick;
        Aborted += (s, e) => _udp.Close();
    }

    private void OnTick(object sender, EventArgs e)
    {
        try
        {
            if (Function.Call<bool>(Hash.NETWORK_IS_SESSION_STARTED))
                return; // online session: do nothing

            bool phone = Function.Call<bool>(Hash.IS_MOBILE_PHONE_CALL_ONGOING);
            bool scripted = Function.Call<bool>(Hash.IS_SCRIPTED_CONVERSATION_ONGOING);
            int wanted = Game.Player.WantedLevel;

            string json = "{\"phone\":" + (phone ? "true" : "false")
                        + ",\"scripted\":" + (scripted ? "true" : "false")
                        + ",\"wanted\":" + wanted + "}";
            byte[] data = Encoding.UTF8.GetBytes(json);
            _udp.Send(data, data.Length, Host, Port);
        }
        catch (Exception)
        {
            // Never crash the game because the telsiz app is not running.
        }
    }
}

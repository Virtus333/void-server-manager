package main

import (
	"fmt"
	"log"
	"net"
	"os"
	"os/signal"
	"syscall"

	"github.com/pion/turn/v3"
)

func main() {
	publicIP := os.Getenv("PUBLIC_IP")
	user := os.Getenv("TURN_USER")
	pass := os.Getenv("TURN_PASS")
	realm := os.Getenv("TURN_REALM")

	if publicIP == "" {
		log.Fatal("PUBLIC_IP muss gesetzt sein")
	}
	if user == "" || pass == "" {
		log.Fatal("TURN_USER und TURN_PASS müssen gesetzt sein")
	}
	if realm == "" {
		realm = "void.local"
	}

	udpListener, err := net.ListenPacket("udp4", "0.0.0.0:3478")
	if err != nil {
		log.Fatalf("UDP Listen Fehler: %v", err)
	}

	s, err := turn.NewServer(turn.ServerConfig{
		Realm: realm,
		AuthHandler: func(username, realm string, srcAddr net.Addr) ([]byte, bool) {
			if username == user {
				return turn.GenerateAuthKey(username, realm, pass), true
			}
			return nil, false
		},
		PacketConnConfigs: []turn.PacketConnConfig{
			{
				PacketConn: udpListener,
				RelayAddressGenerator: &turn.RelayAddressGeneratorPortRange{
					RelayAddress: net.ParseIP(publicIP),
					Address:      "0.0.0.0",
					MinPort:      49160,
					MaxPort:      49200,
				},
			},
		},
	})
	if err != nil {
		log.Fatalf("TURN Server Fehler: %v", err)
	}

	fmt.Printf("Void TURN Server laeuft auf UDP 3478 (Relay 49160-49200, Public IP: %s)\n", publicIP)

	sigs := make(chan os.Signal, 1)
	signal.Notify(sigs, syscall.SIGINT, syscall.SIGTERM)
	<-sigs

	if err := s.Close(); err != nil {
		log.Panic(err)
	}
}

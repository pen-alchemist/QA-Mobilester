import React, { useState } from 'react';
import { Alert, Button, SafeAreaView, ScrollView, Text, TextInput } from 'react-native';

export default function App() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [status, setStatus] = useState('Ready');
  return (
    <SafeAreaView>
      <ScrollView testID="form">
        <Text style={{ fontSize: 26 }}>QA Mobilester fixture</Text>
        <TextInput testID="username_input" accessibilityLabel="username_input" placeholder="Email" value={username} onChangeText={setUsername} />
        <TextInput testID="password_input" accessibilityLabel="password_input" placeholder="Password" value={password} onChangeText={setPassword} secureTextEntry />
        <Button testID="login_button" title="Log in" onPress={() => { const value = username && password ? 'Welcome' : 'Enter credentials'; setStatus(value); Alert.alert(value); }} />
        <Button testID="submit_button" title="Submit" onPress={() => setStatus('Submitted')} />
        <Text testID="status_label">{status}</Text>
        <Button title="Load delayed content" onPress={() => { setStatus('Loading'); setTimeout(() => setStatus('Delayed content ready'), 1500); }} />
        {Array.from({ length: 20 }, (_, index) => <Text key={index}>Dynamic row {index + 1}</Text>)}
      </ScrollView>
    </SafeAreaView>
  );
}

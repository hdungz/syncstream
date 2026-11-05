import { Amplify } from "aws-amplify";

export const config = {
  userPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID as string,
  userPoolClientId: import.meta.env.VITE_COGNITO_CLIENT_ID as string,
  region: import.meta.env.VITE_AWS_REGION as string,
};

if (!(import.meta.env.DEV && import.meta.env.VITE_MOCK === "1")) {
  for (const [key, value] of Object.entries(config)) {
    if (!value)
      throw new Error(`Thiếu cấu hình ${key}. Kiểm tra tệp môi trường Vite.`);
  }

  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
      },
    },
  });
}
